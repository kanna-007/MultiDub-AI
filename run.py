import uvicorn

if __name__ == "__main__":
    print("==========================================================")
    print("   MultiDub AI — Multilingual Video Dubbing Platform")
    print("   Open in your browser: http://127.0.0.1:8000")
    print("==========================================================")
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=False)
