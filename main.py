import os
import uuid
import json
import logging
import asyncio
import shutil

import aiofiles
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from gemini import parse_question_with_llm, answer_with_data
from task_engine import run_python_code

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "uploads"
MAX_FILE_SIZE_MB = 20
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 300

os.makedirs(UPLOAD_DIR, exist_ok=True)


@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    with open("frontend.html", "r") as f:
        return HTMLResponse(content=f.read())


def last_n_words(s, n=25):
    words = str(s).split()
    return " ".join(words[-n:])


def is_csv_empty(csv_path):
    return not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0


def get_logger(request_id: str, log_path: str) -> logging.Logger:
    logger = logging.getLogger(request_id)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(log_path)
    fh.setFormatter(formatter)
    sh = logging.StreamHandler()
    sh.setFormatter(formatter)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


async def _process_request(request: Request, request_folder: str, logger: logging.Logger):
    llm_response_file_path = os.path.join(request_folder, "llm_response.txt")

    form = await request.form()
    question_text = None
    saved_files = {}

    for field_name, value in form.items():
        if hasattr(value, "filename") and value.filename:
            file_data = await value.read()
            if len(file_data) > MAX_FILE_SIZE_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"File '{value.filename}' exceeds the {MAX_FILE_SIZE_MB}MB limit.",
                )
            file_path = os.path.join(request_folder, value.filename)
            async with aiofiles.open(file_path, "wb") as f:
                await f.write(file_data)
            saved_files[field_name] = file_path

            if field_name == "question.txt":
                async with aiofiles.open(file_path, "r") as f:
                    question_text = await f.read()
        else:
            saved_files[field_name] = value

    if question_text is None and saved_files:
        first_file = next(iter(saved_files.values()))
        async with aiofiles.open(first_file, "r") as f:
            question_text = await f.read()

    logger.info("Step-2: Files received: %s", saved_files)

    # Step 3: Get scraping code from LLM
    response = None
    for attempt in range(3):
        logger.info("Step-3: Getting scrape code from LLM. Attempt %d", attempt)
        try:
            response = await parse_question_with_llm(
                question_text=question_text,
                uploaded_files=saved_files,
                folder=request_folder,
            )
            if isinstance(response, dict):
                with open(llm_response_file_path, "a") as f:
                    entry = dict(response)
                    entry["comment"] = f"Step-3: Attempt {attempt}"
                    json.dump(entry, f, indent=4)
                break
        except Exception as e:
            question_text = question_text + last_n_words(str(e), 50)
            logger.error("Step-3: Error parsing LLM result. %s", last_n_words(str(e)))

    if not isinstance(response, dict):
        logger.error("Could not get valid response from LLM after retries.")
        return JSONResponse({"message": "Error: Could not get valid response from LLM after retries."})

    logger.info("Step-3: LLM response: %s", last_n_words(str(response)))

    # Step 4: Execute scraping code
    execution_result = await run_python_code(response["code"], response["libraries"], folder=request_folder)
    with open(llm_response_file_path, "a") as f:
        entry = dict(execution_result)
        entry["comment"] = "Step-4: Execution result"
        json.dump(entry, f, indent=4)

    logger.info("Step-4: Execution result: %s", last_n_words(str(execution_result["output"])))

    count = 0
    while execution_result["code"] != 1 and count < 3:
        logger.error("Step-4: Scraping error. Attempt %d", count)
        new_question_text = str(question_text) + " previous time this error occurred: " + last_n_words(str(execution_result["output"]), 50)
        try:
            response = await parse_question_with_llm(
                question_text=new_question_text,
                uploaded_files=saved_files,
                folder=request_folder,
            )
            with open(llm_response_file_path, "a") as f:
                entry = dict(response)
                entry["comment"] = f"Step-4: Retry {count}"
                json.dump(entry, f, indent=4)
        except Exception as e:
            logger.error("Step-4: Error reading LLM JSON. %s", last_n_words(str(e)))
            count += 1
            continue

        logger.info("Step-4: LLM response: %s", last_n_words(str(response)))
        execution_result = await run_python_code(response["code"], response["libraries"], folder=request_folder)
        logger.info("Step-4: Execution result: %s", last_n_words(str(execution_result["output"])))

        csv_path = os.path.join(request_folder, "data.csv")
        for csv_retry in range(3):
            if not (os.path.exists(csv_path) and is_csv_empty(csv_path)):
                break
            logger.warning("data.csv is empty. Retrying. Attempt %d", csv_retry + 1)
            response = await parse_question_with_llm(
                question_text=new_question_text + " data.csv is empty.",
                uploaded_files=saved_files,
                folder=request_folder,
            )
            with open(llm_response_file_path, "a") as f:
                entry = dict(response)
                entry["comment"] = f"Step-4: CSV retry {csv_retry + 1}"
                json.dump(entry, f, indent=4)
            execution_result = await run_python_code(response["code"], response["libraries"], folder=request_folder)

        count += 1

    if execution_result["code"] != 1:
        logger.error("Scraping failed after all retries.")
        return JSONResponse({"message": "Error: scraping failed after all retries."})

    # Step 5: Get answer code from LLM
    gpt_ans = None
    response_questions = response["questions"]
    for attempt in range(3):
        logger.info("Step-5: Getting answer code from LLM. Attempt %d", attempt)
        try:
            gpt_ans = await answer_with_data(response_questions, folder=request_folder)
            if isinstance(gpt_ans, dict):
                logger.info("Step-5: LLM response: %s", last_n_words(str(gpt_ans.get("code", ""))))
                break
        except Exception as e:
            logger.error("Step-5: Error: %s", e)
            response_questions = str(response["questions"]) + last_n_words(str(e), 50)

    if not isinstance(gpt_ans, dict):
        logger.error("Could not get valid response from answer_with_data after retries.")
        return JSONResponse({"message": "Error: Could not get valid response from answer_with_data after retries."})

    # Step 6: Execute answer code
    try:
        logger.info("Step-6: Executing final code.")
        final_result = await run_python_code(gpt_ans["code"], gpt_ans["libraries"], folder=request_folder)
        logger.info("Step-6: Result: %s", last_n_words(str(final_result["output"])))
    except Exception as e:
        logger.error("Step-6: Exception, retrying. %s", last_n_words(str(e)))
        gpt_ans = await answer_with_data(
            str(response["questions"]) + " Please follow the JSON structure.",
            folder=request_folder,
        )
        final_result = await run_python_code(gpt_ans["code"], gpt_ans["libraries"], folder=request_folder)
        logger.info("Step-6: Retry result: %s", last_n_words(str(final_result["output"])))

    json_valid = True
    count = 0
    while final_result["code"] != 1 and count < 3:
        logger.error("Step-6: Execution error. Attempt %d", count + 2)
        new_question_text = str(response["questions"]) + " previous time this error occurred: " + last_n_words(str(final_result["output"]), 50)
        if not json_valid:
            new_question_text += " Follow the structure {'code': '', 'libraries': ''}"
        try:
            gpt_ans = await answer_with_data(new_question_text, folder=request_folder)
            logger.info("Step-5: LLM response: %s", last_n_words(str(gpt_ans.get("code", ""))))
        except Exception as e:
            logger.error("Step-5: JSON parse error. %s", last_n_words(str(e)))
            json_valid = False
            count += 1
            continue
        try:
            final_result = await run_python_code(gpt_ans["code"], gpt_ans["libraries"], folder=request_folder)
            logger.info("Step-6: Result: %s", last_n_words(str(final_result["output"])))
            json_valid = True
        except Exception as e:
            logger.error("Step-6: Exception: %s", e)
            count -= 1
        count += 1

    result_path = os.path.join(request_folder, "result.json")

    if final_result["code"] != 1:
        if os.path.exists(result_path):
            with open(result_path, "r") as f:
                try:
                    return JSONResponse(content=json.load(f))
                except json.JSONDecodeError:
                    pass
        return JSONResponse({"message": "Error: final code execution failed."})

    with open(result_path, "r") as f:
        try:
            data = json.load(f)
            logger.info("Step-7: Sending result.")
            return JSONResponse(content=data)
        except json.JSONDecodeError as e:
            logger.error("Step-7: JSON decode error: %s", e)
            f.seek(0)
            raw_content = f.read()
            return JSONResponse({"message": f"Error parsing result.json: {e}", "raw_result": raw_content})


@app.post("/api")
async def analyze(request: Request):
    request_id = str(uuid.uuid4())
    request_folder = os.path.join(UPLOAD_DIR, request_id)
    os.makedirs(request_folder, exist_ok=True)

    log_path = os.path.join(request_folder, "app.log")
    logger = get_logger(request_id, log_path)
    logger.info("Step-1: Folder created: %s", request_folder)

    try:
        result = await asyncio.wait_for(
            _process_request(request, request_folder, logger),
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        return result
    except asyncio.TimeoutError:
        logger.error("Request timed out after %d seconds.", REQUEST_TIMEOUT_SECONDS)
        return JSONResponse(
            status_code=504,
            content={"message": f"Request timed out after {REQUEST_TIMEOUT_SECONDS} seconds."},
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unhandled error: %s", e)
        return JSONResponse(status_code=500, content={"message": "Internal server error."})
    finally:
        # Clean up upload folder after response is sent
        try:
            shutil.rmtree(request_folder, ignore_errors=True)
        except Exception:
            pass
