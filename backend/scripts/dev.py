"""Start the local teacher app from backend with python -m scripts.dev."""
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from sqlalchemy import select
import uvicorn

from app.database.models import Teacher
from app.database.session import ROOT, Sessions, engine


@contextmanager
def frontend():
    folder = ROOT.parent / "frontend"
    vite = folder / "node_modules" / "vite" / "bin" / "vite.js"
    node = shutil.which("node")
    if not node or not vite.is_file():
        sys.exit("Cần Node.js và npm ci trong thư mục frontend.")
    env = dict(os.environ, VITE_USE_MOCK="false", VITE_API_BASE_URL="/api",
               VITE_API_PROXY_TARGET="http://127.0.0.1:8000")
    with subprocess.Popen([node, str(vite), "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
                          cwd=folder, env=env) as process:
        try:
            yield
        finally:
            if process.poll() is None:
                process.terminate()


def main():
    if engine.dialect.name != "sqlite":
        sys.exit("Lệnh dev dùng SQLite cục bộ. Với PostgreSQL, chạy các bước riêng trong README.")
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    with Sessions() as db:
        first_run = not db.scalar(select(Teacher.id).limit(1))
    if first_run:
        email = input("Email giáo viên: ").strip()
        name = input("Tên giáo viên: ").strip()
        subprocess.run([sys.executable, "-m", "scripts.create_teacher", email, name], check=True)
    with frontend():
        print("InkGrade http://127.0.0.1:5173   API http://127.0.0.1:8000/docs")
        uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
