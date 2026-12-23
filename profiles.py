import re
from io import BytesIO

from flask import Response, abort, flash, g, redirect, render_template, request, session, url_for
from mysql.connector import IntegrityError
from PIL import Image, ImageOps
from werkzeug.security import check_password_hash

from accounts import access, site, valid_email
from db import execute, one

PHOTO_LIMIT = 3 * 1024 * 1024
STUDENT_FIELDS = "u.name,s.stream,s.academic_year,s.roll_number,s.phone,u.email"


def read_student(student_id, photo=False):
    """Apply the same registration scope to details and photo requests."""
    fields = "s.photo" if photo else f"u.user_id,{STUDENT_FIELDS},s.photo IS NOT NULL AS has_photo"
    query = f"""SELECT {fields} FROM users u LEFT JOIN student_profiles s ON s.user_id=u.user_id
                WHERE u.role='student' AND u.user_id=%s"""
    args = [student_id]
    if g.user["role"] == "organizer":
        query += """ AND EXISTS (SELECT 1 FROM participants p JOIN events e USING(event_id)
                                 WHERE p.student_id=u.user_id AND e.organizer_id=%s)"""
        args.append(g.user["user_id"])
    elif g.user["role"] != "admin" and student_id != g.user["user_id"]:
        abort(404)
    student = one(query, tuple(args))
    if not student:
        abort(404)
    return student


def encode_photo(upload):
    data = upload.read(PHOTO_LIMIT + 1)
    if len(data) > PHOTO_LIMIT:
        raise ValueError("Choose a photo of 3 MB or less.")
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 16_000_000 or getattr(image, "is_animated", False):
                raise ValueError
            image.thumbnail((512, 512), Image.Resampling.LANCZOS)
            oriented = ImageOps.exif_transpose(image).convert("RGBA")
            # Rebuild only the pixels, discarding source metadata including GPS.
            clean = Image.new("RGB", oriented.size, "white")
            clean.paste(oriented, mask=oriented.getchannel("A"))
            output = BytesIO()
            clean.save(output, "JPEG", quality=88)
            return output.getvalue()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValueError("Choose a valid still JPEG, PNG or WebP photo up to 16 megapixels.") from None


def save_profile(student):
    uid = student["user_id"]
    data = request.form
    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    stream = data.get("stream", "").strip()
    year = data.get("academic_year", "").strip()
    roll = data.get("roll_number", "").strip()
    phone = data.get("phone", "").strip()
    if not name or len(name) > 100 or not name.isprintable():
        raise ValueError("Enter your name using up to 100 characters.")
    if not valid_email(email):
        raise ValueError("Enter a valid email address.")
    if stream and (len(stream) > 100 or not stream.isprintable() or not any(c.isalpha() for c in stream)):
        raise ValueError("Enter a stream with at least one letter and up to 100 characters.")
    if year and not re.fullmatch("[1-8]", year):
        raise ValueError("Choose an academic year from 1 to 8.")
    if roll and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 ./_-]{0,39}", roll):
        raise ValueError("Enter a roll number of up to 40 characters, starting with a letter or digit.")
    if phone:
        digits = re.sub(r"[ ()-]", "", phone)
        if len(phone) > 30 or not re.fullmatch(r"\+?[0-9]{7,15}", digits) or not digits.strip("+0"):
            raise ValueError("Enter a phone number with 7 to 15 digits and an optional country code.")
        phone = digits

    upload = request.files.get("photo")
    remove = data.get("remove_photo") == "1"
    if upload and remove:
        raise ValueError("Choose a replacement photo or remove the current one, one at a time.")
    photo = encode_photo(upload) if upload else None

    account = one("""SELECT email,password_hash,session_version FROM users
                     WHERE user_id=%s AND active=1 AND session_version=%s FOR UPDATE""",
                  (uid, session["version"]))
    if not account:
        abort(403)
    changed = email != account["email"]
    if changed:
        password = data.get("current_password", "")
        if not 1 <= len(password) <= 128 or not check_password_hash(account["password_hash"], password):
            raise ValueError("Enter your current password to change your sign-in email.")
    try:
        execute("UPDATE users SET name=%s,email=%s,session_version=session_version+%s WHERE user_id=%s",
                (name, email, int(changed), uid))
    except IntegrityError as exc:
        if exc.errno != 1062:
            raise
        raise ValueError("That email address is already in use.") from None
    execute("""INSERT INTO student_profiles(user_id,stream,academic_year,roll_number,phone,photo)
               VALUES(%s,%s,%s,%s,%s,%s) AS incoming
               ON DUPLICATE KEY UPDATE stream=incoming.stream,academic_year=incoming.academic_year,
               roll_number=incoming.roll_number,phone=incoming.phone,
               photo=IF(%s,incoming.photo,student_profiles.photo)""",
            (uid, stream or None, year or None, roll or None, phone or None, photo, remove or photo is not None))
    if changed:
        session["version"] = account["session_version"] + 1
    return changed


@site.route("/profile", methods=["GET", "POST"])
@access("student")
def profile():
    student = read_student(g.user["user_id"])
    if request.method == "POST":
        try:
            changed = save_profile(student)
        except ValueError as exc:
            flash(str(exc), "error")
        else:
            flash("Profile saved. Use your new email to sign in." if changed else "Profile saved.", "success")
            return redirect(url_for(".profile"))
    return render_template("profile.html", student=student, editable=True)


@site.get("/students/<int:student_id>")
@access("admin", "organizer")
def student_details(student_id):
    return render_template("profile.html", student=read_student(student_id), editable=False)


@site.get("/students/<int:student_id>/photo")
@access("student", "admin", "organizer")
def student_photo(student_id):
    photo = read_student(student_id, photo=True)["photo"]
    if not photo:
        abort(404)
    return Response(bytes(photo), mimetype="image/jpeg")
