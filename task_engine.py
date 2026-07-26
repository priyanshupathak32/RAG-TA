import subprocess
import sys
import tempfile
import os
from typing import List


async def run_python_code(code: str, libraries: List[str], folder: str = "uploads") -> dict:
    # Step 1: Install all required libraries first
    for lib in libraries:
        try:
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", lib],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except subprocess.CalledProcessError as install_error:
            return {"code": 0, "output": f"Failed to install library '{lib}':\n{install_error}"}

    # Step 2: Write code to a temp file and execute in a subprocess
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as tmp:
        tmp.write(code)
        tmp_path = tmp.name

    try:
        result = subprocess.run(
            [sys.executable, tmp_path],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=os.path.abspath(folder),
        )
        if result.returncode == 0:
            return {"code": 1, "output": result.stdout or "Code executed successfully."}
        else:
            return {"code": 0, "output": f"Error during code execution:\n{result.stderr}"}
    except subprocess.TimeoutExpired:
        return {"code": 0, "output": "Code execution timed out after 120 seconds."}
    except Exception as e:
        return {"code": 0, "output": f"Unexpected error: {e}"}
    finally:
        os.unlink(tmp_path)
