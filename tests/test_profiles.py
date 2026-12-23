import csv
from io import BytesIO, StringIO

from PIL import Image

from profiles import PHOTO_LIMIT


def portrait(color="red"):
    image = Image.new("RGB", (900, 600), color)
    out = BytesIO()
    exif = Image.Exif()
    exif[270] = "Private description"
    image.save(out, "JPEG", exif=exif)
    out.seek(0)
    return out, "portrait.jpg"


def read_csv(response):
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    return list(csv.DictReader(StringIO(response.data.decode("utf-8-sig"))))


def test_registration_scope_and_exports(campus):
    c = campus
    admin, owner, other, student, peer = [c.login(uid) for uid in range(1, 6)]
    guest = c.app.test_client()
    detail, photo = "/students/4", "/students/4/photo"
    for path in (detail, photo, "/profile"):
        assert guest.get(path).location == "/login"
    for client in (admin, owner, other):
        assert client.get("/profile").status_code == 403
        assert c.post(client, "/profile", name="Blocked").status_code == 403
    assert peer.get(detail).status_code == 403
    assert admin.get("/students/1").status_code == 404
    assert b"Not provided" in admin.get(detail).data
    assert b'href="/students/4"' in admin.get("/users?role=student").data
    assert student.get(photo).status_code == 404
    values = dict(name="Student", email="student@example.edu", stream="Physics", academic_year="2",
                  roll_number="002/PH", phone="+1 202 555-0142")
    assert c.post(student, "/profile", **values, user_id=5, photo=portrait()).location == "/profile"
    assert c.scalar("SELECT COUNT(*) FROM student_profiles WHERE user_id=5") == 0
    image = student.get(photo)
    assert image.mimetype == "image/jpeg" and image.headers["Cache-Control"] == "no-store"
    assert Image.open(BytesIO(image.data)).width == 512 and b"Private description" not in image.data
    assert admin.get(photo).data == image.data
    for client in (peer, owner, other):
        assert client.get(photo).status_code == 404
    assert owner.get(detail).status_code == 404
    eid = c.event()
    assert c.post(student, f"/register_event/{eid}").status_code == 302
    assert b'href="/students/4"' in owner.get(f"/participants/{eid}").data
    assert b"002/PH" in owner.get(detail).data and owner.get(photo).data == image.data
    assert other.get(detail).status_code == 404 and other.get(photo).status_code == 404
    assert b"002/PH" not in guest.get(f"/event_details/{eid}").data
    for report in [owner.get(f"/export_participants/{eid}"), admin.get("/reports/students")]:
        row = next(r for r in read_csv(report) if r["Name"] == "Student")
        assert row["Email"] == values["email"] and row["Stream"] == "Physics"
        assert row["Academic Year"] == "2" and row["Roll Number"] == "002/PH"
        assert row["Phone/WhatsApp"] == "'+12025550142"
    assert c.post(admin, f"/edit_event/{eid}", **c.form(organizer_id=3)).status_code == 302
    assert owner.get(detail).status_code == owner.get(photo).status_code == 404
    assert other.get(photo).data == image.data
    assert c.post(admin, f"/participants/{eid}/4/remove").status_code == 302
    assert other.get(detail).status_code == other.get(photo).status_code == 404
    assert c.post(student, "/profile", **values).status_code == 302
    assert student.get(photo).data == image.data
    assert c.post(student, "/profile", **values, photo=portrait("blue")).status_code == 302
    assert student.get(photo).data != image.data
    assert c.post(student, "/profile", **values, remove_photo="1").status_code == 302
    assert student.get(photo).status_code == admin.get(photo).status_code == 404


def test_validation_and_sign_in(campus):
    c = campus
    student, second_device = c.login(6), c.login(6)
    values = dict(name="Updated", email="third@example.edu")
    for change in (dict(name=" "), dict(email="a@b"), dict(academic_year="9"), dict(academic_year="1.5"),
                   dict(phone="junk"), dict(phone="1"*16), dict(phone=" 0000000 "), dict(roll_number="@bad"),
                   dict(stream="x"*101), dict(email="second@example.edu", current_password=c.password),
                   dict(email="changed@example.edu", current_password="bad"),
                   dict(photo=(BytesIO(b"not an image"), "photo.jpg")),
                   dict(photo=(BytesIO(b"x"*(PHOTO_LIMIT+1)), "large.png")),
                   dict(photo=portrait(), remove_photo="1")):
        result = c.post(student, "/profile", **dict(values, **change))
        assert b'role="alert"' in result.data and result.status_code == 200
    assert c.scalar("SELECT name FROM users WHERE user_id=6") == "Third"
    assert not c.scalar("SELECT COUNT(*) FROM student_profiles WHERE user_id=6")
    assert c.post(student, "/profile", **values,
                  photo=(BytesIO(b"x"*(PHOTO_LIMIT+200000)), "large.jpg")).status_code == 413
    assert c.post(student, "/profile", name="Updated", email="Changed@Example.edu",
                  current_password=c.password).status_code == 302
    assert b"changed@example.edu" in student.get("/profile").data
    assert second_device.get("/profile").location == "/login"
    assert c.post(second_device, "/login", role="student", email="changed@example.edu",
                  password=c.password).status_code == 302
