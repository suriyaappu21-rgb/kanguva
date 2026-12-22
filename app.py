
import os
import uuid
import io
import mimetypes
from functools import wraps

from dotenv import load_dotenv
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, abort, send_file
)
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash
from supabase import create_client

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]

# Supabase connection
supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_KEY"]
)

BUCKET_NAME = "kanguva-files"

# Upload settings
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    "py", "js", "html", "css", "java", "c", "cpp",
    "txt", "pdf", "ppt", "pptx", "doc", "docx",
    "zip", "png", "jpg", "jpeg", "webp"
}

ALLOWED_CATEGORIES = {"Code", "PPT", "Other"}


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# Homepage
@app.route("/")
def home():
    result = (
        supabase.table("files")
        .select("*")
        .order("id", desc=True)
        .execute()
    )

    files = result.data or []

    return render_template("index.html", files=files)

# Direct Code Sharing
@app.route("/share-code", methods=["GET", "POST"])
def share_code():

    if request.method == "POST":

        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        language = request.form.get("language", "").strip().lower()
        source_code = request.form.get("source_code", "").strip()

        allowed_languages = [
            "python", "javascript", "html", "css",
            "java", "c", "cpp", "text"
        ]

        if not title or not source_code:
            flash("Please enter a title and code.", "error")
            return redirect(url_for("share_code"))

        if language not in allowed_languages:
            flash("Please select a valid programming language.", "error")
            return redirect(url_for("share_code"))

        if len(source_code.encode("utf-8")) > 2 * 1024 * 1024:
            flash("Code size cannot exceed 2 MB.", "error")
            return redirect(url_for("share_code"))

        try:
            supabase.table("files").insert({
                "title": title,
                "description": description,
                "category": "Code",
                "original_name": f"{title}.{language}",
                "stored_name": "",
                "source_code": source_code
            }).execute()

            flash("Your code was shared successfully!", "success")
            return redirect(url_for("home"))

        except Exception as error:
            print("CODE SHARE ERROR:", error)
            flash("Unable to share code. Please try again.", "error")
            return redirect(url_for("share_code"))

    return render_template("share_code.html")
# Upload page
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

        file_data = uploaded_file.read()

        content_type = (
            uploaded_file.mimetype
            or mimetypes.guess_type(original_name)[0]
            or "application/octet-stream"
        )

        storage_uploaded = False

        try:
            # Upload file to Supabase Storage
            supabase.storage.from_(BUCKET_NAME).upload(
                stored_name,
                file_data,
                file_options={
                    "content-type": content_type,
                    "upsert": "false"
                }
            )

            storage_uploaded = True

            # Save file information to Supabase Database
            supabase.table("files").insert({
                "title": title,
                "description": description,
                "category": category,
                "original_name": original_name,
                "stored_name": stored_name
            }).execute()

            flash(
                "Your file was uploaded successfully!",
                "success"
            )

            return redirect(url_for("home"))

        except Exception as error:

            print("UPLOAD ERROR:", error)

            # Remove uploaded file if database insert fails
            if storage_uploaded:
                try:
                    supabase.storage.from_(BUCKET_NAME).remove(
                        [stored_name]
                    )
                except Exception as cleanup_error:
                    print("STORAGE CLEANUP ERROR:", cleanup_error)

            flash(
                "Upload failed. Please try again.",
                "error"
            )

            return redirect(url_for("upload_file"))

    return render_template("upload.html")


# Download file from private Supabase bucket
@app.route("/download/<int:file_id>")
def download_file(file_id):

    result = (
        supabase.table("files")
        .select("*")
        .eq("id", file_id)
        .limit(1)
        .execute()
    )

    if not result.data:
        abort(404)

    file_record = result.data[0]

    try:
        file_data = supabase.storage.from_(BUCKET_NAME).download(
            file_record["stored_name"]
        )

        content_type = (
            mimetypes.guess_type(file_record["original_name"])[0]
            or "application/octet-stream"
        )

        return send_file(
            io.BytesIO(file_data),
            mimetype=content_type,
            as_attachment=True,
            download_name=file_record["original_name"]
        )

    except Exception as error:
        print("DOWNLOAD ERROR:", error)
        flash("Unable to download this file. Please try again.", "error")
        return redirect(url_for("home"))

# Code Preview
@app.route("/view/<int:file_id>")
def view_code(file_id):

    result = (
        supabase.table("files")
        .select("*")
        .eq("id", file_id)
        .limit(1)
        .execute()
    )

    if not result.data:
        abort(404)

    file_record = result.data[0]

    extension = file_record["original_name"].rsplit(".", 1)[-1].lower()

    language_map = {
        "py": "python",
        "python": "python",
        "js": "javascript",
        "javascript": "javascript",
        "html": "xml",
        "css": "css",
        "java": "java",
        "c": "c",
        "cpp": "cpp",
        "txt": "plaintext",
        "text": "plaintext"
    }

    if extension not in language_map:
        abort(404)

    try:

        # Directly Shared Code - Get from Database
        if file_record.get("source_code") is not None:
            source_code = file_record["source_code"]

        # Uploaded Code File - Get from Supabase Storage
        else:
            file_data = supabase.storage.from_(BUCKET_NAME).download(
                file_record["stored_name"]
            )

            if len(file_data) > 2 * 1024 * 1024:
                abort(413)

            source_code = file_data.decode("utf-8-sig")

    except UnicodeDecodeError:
        flash("Unable to display this file as text.", "error")
        return redirect(url_for("home"))

    except Exception as error:
        print("CODE PREVIEW ERROR:", error)
        flash("Unable to load code preview.", "error")
        return redirect(url_for("home"))

    return render_template(
        "view.html",
        file=file_record,
        source_code=source_code,
        language=language_map[extension]
    )

# PDF Preview
@app.route("/pdf-preview/<int:file_id>")
def view_pdf(file_id):

    result = (
        supabase.table("files")
        .select("*")
        .eq("id", file_id)
        .limit(1)
        .execute()
    )

    if not result.data:
        abort(404)

    file_record = result.data[0]

    extension = file_record["original_name"].rsplit(".", 1)[-1].lower()

    if extension != "pdf":
        abort(404)

    try:
        file_data = supabase.storage.from_(BUCKET_NAME).download(
            file_record["stored_name"]
        )

        return send_file(
            io.BytesIO(file_data),
            mimetype="application/pdf",
            as_attachment=False,
            download_name=file_record["original_name"]
        )

    except Exception as error:
        print("PDF PREVIEW ERROR:", error)
        abort(500)
# File size error
@app.errorhandler(413)
def file_too_large(error):
    flash(
        "File is too large. Maximum allowed size is 25 MB.",
        "error"
    )
    return redirect(url_for("upload_file"))


# Admin protection
def admin_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))

        return function(*args, **kwargs)

    return wrapper


# Admin login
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


# Admin dashboard
@app.route("/admin")
@admin_required
def admin_dashboard():

    result = (
        supabase.table("files")
        .select("*")
        .order("id", desc=True)
        .execute()
    )

    files = result.data or []
    total_files = len(files)

    return render_template(
        "admin_dashboard.html",
        files=files,
        total_files=total_files
    )


# Admin delete file
@app.route("/admin/delete/<int:file_id>", methods=["POST"])
@admin_required
def admin_delete_file(file_id):

    result = (
        supabase.table("files")
        .select("*")
        .eq("id", file_id)
        .limit(1)
        .execute()
    )

    if not result.data:
        abort(404)

    file_record = result.data[0]

    try:
        # Delete from Supabase Storage
        supabase.storage.from_(BUCKET_NAME).remove(
            [file_record["stored_name"]]
        )

        # Delete database record
        supabase.table("files").delete().eq(
            "id", file_id
        ).execute()

        flash("Resource deleted successfully.", "success")

    except Exception as error:
        print("DELETE ERROR:", error)
        flash("Unable to delete this resource.", "error")

    return redirect(url_for("admin_dashboard"))


# Admin logout
@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():

    session.clear()

    return redirect(url_for("admin_login"))


if __name__ == "__main__":
    app.run(debug=True)
