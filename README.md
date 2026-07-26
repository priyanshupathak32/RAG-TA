# RAG-TA

An AI-powered Teaching Assistant that accepts file uploads, scrapes/reads data, and answers questions using Gemini 2.5 Flash.

---

## 🚀 Features
- Upload files and ask questions about them
- Automatically scrapes or reads data to answer queries
- Powered by **Gemini 2.5 Flash**
- REST API built with **FastAPI**
- Simple HTML frontend included

---

## 🔑 Prerequisites

- **Google API Key** → [aistudio.google.com/apikey](https://aistudio.google.com/apikey)

---

## ☁️ Option 1: Deploy on Render (Recommended — Free, Always-On)

1. Fork or push this repo to your GitHub
2. Go to [render.com](https://render.com) → **New** → **Web Service**
3. Connect your GitHub repo — Render auto-detects the `Dockerfile`
4. Add environment variable:
   ```
   GENAI_API_KEY = your_google_api_key
   ```
5. Click **Deploy**

Your API will be live at:
```
https://<your-app>.onrender.com/api
```

> **Note:** Free tier sleeps after 15 min of inactivity. First request after sleep takes ~30s to wake up.

---

## 🖥️ Option 2: Run Locally with ngrok

### Prerequisites
- Python 3.8+
- ngrok account → [ngrok.com](https://ngrok.com)

### Setup

1. Create `env_variables.txt` in the project root:
   ```
   GENAI_API_KEY=your_google_api_key
   NGROK_AUTHTOKEN=your_ngrok_authtoken
   ```

2. Make the script executable and run:
   ```bash
   chmod +x start.sh
   ./start.sh
   ```

3. Copy the public ngrok URL and append `/api`:
   ```
   https://xxxx.ngrok-free.app/api
   ```

> For a static URL, claim a free domain at [dashboard.ngrok.com/domains](https://dashboard.ngrok.com/domains) and update the last line of `start.sh` with `--domain=your-static-domain`.

---

## 🌐 Using the Frontend

1. Open your deployment URL in the browser (e.g. `https://your-app.onrender.com`)
2. Click **Choose Files** and select one or more files
3. Click **Submit**
4. The answer will appear below the form

![Frontend](photos/Frontend.png)

---

## 📡 API

**POST** `/api`

- Accepts `multipart/form-data` with one or more files
- Include a `question.txt` file with your question, or it reads the first uploaded file as the question
- Returns a JSON response with the answer

---

## 🛠️ Common Issues

**Uvicorn won't stop (local only)**
```bash
pkill -f uvicorn
```

**Environment variable not set**
Make sure `GENAI_API_KEY` is set — either in `env_variables.txt` (local) or in Render's environment variables (cloud).
