
import os
import sqlite3
import uuid
from datetime import datetime
from functools import wraps
from dotenv import load_dotenv
from flask import session
from werkzeug.security import check_password_hash
from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, send_from_directory, abort
)
from werkzeug.utils import secure_filename
load_dotenv()
app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]

# Storage settings
UPLOAD_FOLDER = os.path.join(app.root_path, "uploads")
DATABASE = os.path.join(app.root_path, "kanguva.db")

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {
    "py", "js", "html", "css", "java", "c", "cpp",
    "txt", "pdf", "ppt", "pptx", "doc", "docx",
    "zip", "png", "jpg", "jpeg", "webp"
}

ALLOWED_CATEGORIES = {"Code", "PPT", "Other"}


def get_db():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                category TEXT NOT NULL,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                uploaded_at TEXT NOT NULL
            )
        """)


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


@app.route("/")
def home():
    with get_db() as db:
        files = db.execute(
            "SELECT * FROM files ORDER BY id DESC"
        ).fetchall()

    return render_template("index.html", files=files)


@app.route("/upload", methods=["GET", "POST"])
def upload_file():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        uploaded_file = request.files.get("file")

        if not title:
            flash("Please enter a file title.", "error")
            return redirect(url_for("upload_file"))

        if category not in ALLOWED_CATEGORIES:
            flash("Please select a valid category.", "error")
            return redirect(url_for("upload_file"))

        if not uploaded_file or uploaded_file.filename == "":
            flash("Please choose a file.", "error")
            return redirect(url_for("upload_file"))

        original_name = secure_filename(uploaded_file.filename)

        if not original_name or not allowed_file(original_name):
            flash("This file type is not allowed.", "error")
            return redirect(url_for("upload_file"))

        extension = original_name.rsplit(".", 1)[1].lower()
        stored_name = f"{uuid.uuid4().hex}.{extension}"
        file_path = os.path.join(UPLOAD_FOLDER, stored_name)

        uploaded_file.save(file_path)

        try:
            with get_db() as db:
                db.execute("""
                    INSERT INTO files
                    (title, description, category, original_name,
                     stored_name, uploaded_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    title,
                    description,
                    category,
                    original_name,
                    stored_name,
                    datetime.now().strftime("%Y-%m-%d %H:%M")
                ))
        except Exception:
            if os.path.exists(file_path):
                os.remove(file_path)
            raise

        flash("Your file was uploaded successfully!", "success")
        return redirect(url_for("home"))

    return render_template("upload.html")


@app.route("/download/<int:file_id>")
def download_file(file_id):
    with get_db() as db:
        file_record = db.execute(
            "SELECT * FROM files WHERE id = ?", (file_id,)
        ).fetchone()

    if file_record is None:
        abort(404)

    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        file_record["stored_name"],
        as_attachment=True,
        download_name=file_record["original_name"]
    )


@app.errorhandler(413)
def file_too_large(error):
    flash("File is too large. Maximum allowed size is 25 MB.", "error")
    return redirect(url_for("upload_file"))


init_db()
def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return function(*args, **kwargs)
    return wrapper


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        admin_username = os.environ.get("ADMIN_USERNAME", "")
        password_hash = os.environ.get("ADMIN_PASSWORD_HASH", "")

        if (
            username == admin_username
            and password_hash
            and check_password_hash(password_hash, password)
        ):
            session.clear()
            session["is_admin"] = True
            return redirect(url_for("admin_dashboard"))

        flash("Invalid username or password.", "error")

    return render_template("admin_login.html")


@app.route("/admin")
@admin_required
def admin_dashboard():
    with get_db() as db:
        files = db.execute(
            "SELECT * FROM files ORDER BY id DESC"
        ).fetchall()

        total_files = db.execute(
            "SELECT COUNT(*) FROM files"
        ).fetchone()[0]

    return render_template(
        "admin_dashboard.html",
        files=files,
        total_files=total_files
    )


@app.route("/admin/delete/<int:file_id>", methods=["POST"])
@admin_required
def admin_delete_file(file_id):
    with get_db() as db:
        file_record = db.execute(
            "SELECT * FROM files WHERE id = ?", (file_id,)
        ).fetchone()

        if file_record is None:
            abort(404)

        file_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            file_record["stored_name"]
        )

        db.execute("DELETE FROM files WHERE id = ?", (file_id,))

    if os.path.isfile(file_path):
        os.remove(file_path)

    flash("Resource deleted successfully.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))
if __name__ == "__main__":
    app.run(debug=True)
