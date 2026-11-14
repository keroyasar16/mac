import os

from waitress import serve

from app import app


def main():
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get(
        "APP_HOST",
        "0.0.0.0" if "PORT" in os.environ else "127.0.0.1",
    )
    serve(app, host=host, port=port, threads=8)


if __name__ == "__main__":
    main()
