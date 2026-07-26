import os
import json
from google import genai
from google.genai import types

MODEL_NAME = "gemini-2.0-flash"

SYSTEM_PROMPT = """
You are a data extraction and analysis assistant.
Your job is to:
1. Write Python code that scrapes the relevant data needed to answer the user's query. If no URLs are given, see the "uploads" folder and read the files provided there and give relevant metadata.
2. List all Python libraries that need to be installed for your code to run.
3. Identify and output the main questions that the user is asking, so they can be answered after the data is scraped.

You must respond **only** in valid JSON following the given schema:
{
  "code": "string — Python scraping code as plain text",
  "libraries": ["string — names of required libraries"],
  "questions": ["string — extracted questions"]
}
Do not include explanations, comments, or extra text outside the JSON.
"""

SYSTEM_PROMPT2 = """
You are a data analysis assistant.
Your job is to:
1. Write Python code to solve the given questions using the provided metadata.
2. List all Python libraries that need to be installed for the code to run.
3. Add code to save the result to "{folder}/result.json" or a suitable file type (e.g. "{folder}/img.png" for images).

Do not include explanations, comments, or extra text outside the JSON.
"""


def _get_client() -> genai.Client:
    api_key = os.getenv("GENAI_API_KEY")
    if not api_key:
        raise ValueError("GENAI_API_KEY environment variable is not set.")
    return genai.Client(api_key=api_key)


def _ensure_file(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        open(path, "w").close()


async def parse_question_with_llm(question_text, uploaded_files=None, urls=None, folder="uploads"):
    uploaded_files = uploaded_files or []
    urls = urls or []

    user_prompt = f"""
Question:
"{question_text}"

Uploaded files:
"{uploaded_files}"

URLs:
"{urls}"

You are a data extraction specialist.
Your task is to generate Python 3 code that loads, scrapes, or reads the data needed to answer the user's question.

1(a). Always store the final dataset as {folder}/data.csv. Store other files in the same folder. Add the path and a brief description to "{folder}/metadata.txt".
1(b). Collect metadata (df.info, df.columns, df.head(), etc.) into "{folder}/metadata.txt" to help another model generate code. Add code to create any missing folders like "{folder}".

2. Do not perform any analysis or answer the question. Only write code to collect or add metadata.

3. The code must be self-contained and runnable without manual edits.

4. Use only Python standard libraries plus pandas, numpy, beautifulsoup4, and requests unless otherwise necessary.

5. If the data source is a webpage, download and parse it. If it's a CSV/Excel, read it directly.

6. Do not explain the code. Output only valid Python code.

7. Just scrape the data, don't do anything fancy.

Return a JSON with:
1. The 'code' field — Python code that collects the data.
2. The 'libraries' field — list of required pip install packages (exclude stdlib packages like io).
3. The 'questions' field — list of extracted questions.

Only return JSON like:
{{
  "code": "<...>",
  "libraries": ["pandas", "matplotlib"],
  "questions": ["..."]
}}

Do not try to solve the questions. In metadata also add JSON answer format if present.
"""

    client = _get_client()
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=[SYSTEM_PROMPT, user_prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        ),
    )

    _ensure_file(os.path.join(folder, "metadata.txt"))
    return json.loads(response.text)


async def answer_with_data(question_text, folder="uploads"):
    metadata_path = os.path.join(folder, "metadata.txt")
    with open(metadata_path, "r") as f:
        metadata = f.read()

    system_prompt2 = SYSTEM_PROMPT2.format(folder=folder)

    user_prompt = f"""
Question:
{question_text}

metadata:
{metadata}

Return a JSON with:
1. The 'code' field — Python code that answers the question.
2. The 'libraries' field — list of required pip install packages (exclude stdlib packages like "io").
3. Your output will be executed inside a Python subprocess.
4. Convert any image/visualisation into base64 PNG and add it to the result.

You must respond **only** in valid JSON with these properties:
  "code": "string — Python code as plain text",
  "libraries": ["string — names of required libraries"]

Follow the answer format and save the answer to result as a JSON file.
"""

    _ensure_file(os.path.join(folder, "result.json"))

    client = _get_client()
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=[system_prompt2, user_prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        ),
    )

    return json.loads(response.text)
