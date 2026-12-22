import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    # Load the embedding model in the background so the first chat answer is not slow.
    # (With the debug reloader only the child process should do it.)
    if not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        from modules.business_assistant import warmup_async
        warmup_async()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=debug)
