"""Business logos: upload validation and re-encoding, owner-only writes, member reads, tenant isolation (RLS)."""
import io
import uuid

from PIL import Image
from sqlalchemy import text

from app.businesses.logo import OUTPUT_SIDE, process_logo
from tests.conftest import ONBOARDING


def _png(w=800, h=400, color=(200, 30, 30, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def _jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (300, 200), (10, 120, 60))
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"        # Make
    exif[0x0112] = 6                  # Orientation: rotate 90 degrees
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif.tobytes())
    return buf.getvalue()


async def _owner_with_business(client, email="salem@example.com") -> str:
    await client.register(email=email)
    r = await client.post("/api/v1/businesses", json=ONBOARDING)
    assert r.status_code == 201
    return r.json()["id"]


async def _put(client, bid: str, data: bytes, name="logo.png", ctype="image/png"):
    return await client.put(f"/api/v1/businesses/{bid}/logo", files={"file": (name, data, ctype)})


def test_process_logo_reencodes_resizes_and_strips_metadata():
    out, w, h = process_logo(_jpeg_with_exif())
    img = Image.open(io.BytesIO(out))
    assert img.format == "WEBP"
    assert (w, h) == (200, 300)                      # EXIF orientation applied, then dropped
    assert "exif" not in img.info and b"SecretCam" not in out
    out, w, h = process_logo(_png(2000, 1000))
    assert max(w, h) == OUTPUT_SIDE and (w, h) == (512, 256)


async def test_upload_get_and_delete_logo(client):
    bid = await _owner_with_business(client)
    assert (await client.get(f"/api/v1/businesses/{bid}")).json()["logo_version"] is None
    assert (await client.get(f"/api/v1/businesses/{bid}/logo")).status_code == 404

    r = await _put(client, bid, _png())
    assert r.status_code == 200, r.text
    version = r.json()["logo_version"]
    assert len(version) == 16 and r.json()["width"] == 512
    assert (await client.get(f"/api/v1/businesses/{bid}")).json()["logo_version"] == version

    g = await client.get(f"/api/v1/businesses/{bid}/logo")
    assert g.status_code == 200
    assert g.headers["content-type"] == "image/webp"
    assert g.headers["x-content-type-options"] == "nosniff"
    assert g.headers["content-security-policy"].startswith("default-src 'none'")
    assert g.headers["cache-control"].startswith("private")
    assert Image.open(io.BytesIO(g.content)).format == "WEBP"
    again = await client.get(f"/api/v1/businesses/{bid}/logo", headers={"if-none-match": g.headers["etag"]})
    assert again.status_code == 304 and again.content == b""

    assert (await client.delete(f"/api/v1/businesses/{bid}/logo")).status_code == 204
    assert (await client.get(f"/api/v1/businesses/{bid}/logo")).status_code == 404
    assert (await client.get(f"/api/v1/businesses/{bid}")).json()["logo_version"] is None


async def test_upload_rejects_non_images_and_oversized_files(client):
    bid = await _owner_with_business(client)
    html = b"<html><script>alert(1)</script></html>"
    r = await _put(client, bid, html, name="logo.png", ctype="image/png")   # lying content-type
    assert r.status_code == 422 and r.json()["error"]["code"] == "logo_invalid_image"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert (await _put(client, bid, svg, name="x.svg", ctype="image/svg+xml")).status_code == 422
    gif = io.BytesIO()
    Image.new("RGB", (10, 10)).save(gif, "GIF")
    assert (await _put(client, bid, gif.getvalue(), name="x.gif", ctype="image/gif")).status_code == 422
    assert (await _put(client, bid, _png()[:60])).status_code == 422           # truncated
    big = b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 10)
    r = await _put(client, bid, big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "logo_too_large"
    huge = io.BytesIO()
    Image.new("1", (8000, 8000)).save(huge, "PNG")                               # tiny file, huge canvas
    assert len(huge.getvalue()) < 2 * 1024 * 1024
    r = await _put(client, bid, huge.getvalue())
    assert r.status_code == 422 and r.json()["error"]["code"] == "logo_dimensions"
    assert (await client.get(f"/api/v1/businesses/{bid}/logo")).status_code == 404   # nothing stored


async def test_logo_upload_is_audited(client, migrator_engine):
    bid = await _owner_with_business(client)
    assert (await _put(client, bid, _png())).status_code == 200
    async with migrator_engine.connect() as c:
        n = (await c.execute(text("SELECT count(*) FROM audit_logs WHERE action='business.logo_updated' "
                                  "AND business_id = :b"), {"b": bid})).scalar_one()
    assert n == 1


async def test_other_tenant_cannot_read_or_change_logo(client, client2):
    bid = await _owner_with_business(client)
    assert (await _put(client, bid, _png())).status_code == 200
    await _owner_with_business(client2, email="b@example.com")
    assert (await client2.get(f"/api/v1/businesses/{bid}/logo")).status_code == 404
    assert (await _put(client2, bid, _png(color=(0, 0, 0, 255)))).status_code == 404
    assert (await client2.delete(f"/api/v1/businesses/{bid}/logo")).status_code == 404
    assert (await client.get(f"/api/v1/businesses/{bid}/logo")).status_code == 200   # untouched


async def test_member_can_read_but_not_change_logo(client, client2, migrator_engine):
    bid = await _owner_with_business(client)
    assert (await _put(client, bid, _png())).status_code == 200
    await client2.register(email="member@example.com")
    async with migrator_engine.begin() as c:
        uid = (await c.execute(text("SELECT id FROM users WHERE email='member@example.com'"))).scalar_one()
        await c.execute(text("INSERT INTO business_members (business_id, user_id, member_role, created_at) "
                             "VALUES (:b, :u, 'member', now())"), {"b": bid, "u": uid})
    assert (await client2.get(f"/api/v1/businesses/{bid}/logo")).status_code == 200
    r = await _put(client2, bid, _png())
    assert r.status_code == 403 and r.json()["error"]["code"] == "logo_owner_only"
    assert (await client2.delete(f"/api/v1/businesses/{bid}/logo")).status_code == 403


async def test_rls_hides_logos_of_other_businesses(client, client2, app_engine):
    a = await _owner_with_business(client)
    b = await _owner_with_business(client2, email="b@example.com")
    assert (await _put(client, a, _png())).status_code == 200
    conn = await app_engine.connect()
    try:
        await conn.execute(text("SELECT set_config('app.business_id', :b, false)"), {"b": b})
        assert (await conn.execute(text("SELECT count(*) FROM business_logos"))).scalar_one() == 0
        upd = await conn.execute(text("UPDATE business_logos SET sha256='x' WHERE business_id = :a"), {"a": a})
        assert upd.rowcount == 0
        await conn.execute(text("SELECT set_config('app.business_id', :a, false)"), {"a": a})
        assert (await conn.execute(text("SELECT count(*) FROM business_logos"))).scalar_one() == 1
    finally:
        await conn.rollback()
        await conn.close()


async def test_logo_is_deleted_with_its_business(client, migrator_engine):
    bid = await _owner_with_business(client)
    assert (await _put(client, bid, _png())).status_code == 200
    async with migrator_engine.begin() as c:
        await c.execute(text("DELETE FROM businesses WHERE id = :b"), {"b": uuid.UUID(bid)})
        assert (await c.execute(text("SELECT count(*) FROM business_logos"))).scalar_one() == 0


async def test_report_pdf_carries_the_logo(client):
    bid = await _owner_with_business(client)
    url = f"/api/v1/businesses/{bid}/reports/pdf?period=month&lang=ar"
    plain = await client.get(url)
    assert plain.status_code == 200 and b"/Subtype /Image" not in plain.content
    assert (await _put(client, bid, _png())).status_code == 200
    with_logo = await client.get(url)
    assert with_logo.status_code == 200 and with_logo.content.startswith(b"%PDF")
    assert b"/Subtype /Image" in with_logo.content


async def test_account_export_includes_the_logo(client):
    import zipfile

    bid = await _owner_with_business(client)
    names = zipfile.ZipFile(io.BytesIO((await client.get("/api/v1/auth/me/export")).content)).namelist()
    assert f"business-{bid}/logo.webp" not in names
    assert (await _put(client, bid, _png())).status_code == 200
    z = zipfile.ZipFile(io.BytesIO((await client.get("/api/v1/auth/me/export")).content))
    assert Image.open(io.BytesIO(z.read(f"business-{bid}/logo.webp"))).format == "WEBP"
