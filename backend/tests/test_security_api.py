from __future__ import annotations

import tempfile
import time
from pathlib import Path

import httpx
import numpy as np
from app.geospatial.raster_io import RasterMetadata, write_geotiff


def _register_and_login(client: httpx.Client, email: str, password: str, name: str) -> tuple[dict[str, str], dict[str, str]]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": name, "password": password},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    headers = {"X-CSRF-Token": data["csrf_token"], "Authorization": f"Bearer {data['access_token']}"}
    return data, headers


def _create_temp_geotiff(path: Path, bands: int = 4) -> None:
    arr = np.ones((bands, 48, 48), dtype=np.float32) * 800.0
    if bands >= 4:
        arr[2, :, :] = 500.0
        arr[3, :, :] = 3200.0
        arr[2, 10:25, 10:25] = 1900.0
        arr[3, 10:25, 10:25] = 1400.0
    meta = RasterMetadata(
        width=48,
        height=48,
        band_count=bands,
        dtype="float32",
        crs_epsg=4326,
        crs_proj4="EPSG:4326",
        nodata=-9999.0,
        pixel_scale_x=0.0001,
        pixel_scale_y=0.0001,
        origin_x=73.80,
        origin_y=20.02,
        bounds=(73.80, 20.0152, 73.8048, 20.02),
        bounds_wgs84=[73.80, 20.0152, 73.8048, 20.02],
        bounds_geojson={},
        backend_used="test",
    )
    write_geotiff(path, arr, meta, nodata=-9999.0)


def _create_single_band_geotiff(path: Path, fill_value: float) -> None:
    arr = np.full((1, 48, 48), fill_value, dtype=np.float32)
    meta = RasterMetadata(
        width=48,
        height=48,
        band_count=1,
        dtype="float32",
        crs_epsg=4326,
        crs_proj4="EPSG:4326",
        nodata=-9999.0,
        pixel_scale_x=0.0001,
        pixel_scale_y=0.0001,
        origin_x=73.80,
        origin_y=20.02,
        bounds=(73.80, 20.0152, 73.8048, 20.02),
        bounds_wgs84=[73.80, 20.0152, 73.8048, 20.02],
        bounds_geojson={},
        backend_used="test",
    )
    write_geotiff(path, arr, meta, nodata=-9999.0)


def test_unauthenticated_access_rejected(api_client: httpx.Client):
    assert api_client.get("/api/farms").status_code == 401
    assert api_client.get("/api/ndvi").status_code == 401
    assert api_client.get("/api/admin/users").status_code == 401


def test_security_headers_present(api_client: httpx.Client):
    res = api_client.get("/api/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"


def test_demo_isolation_sharing_separate_bands_and_public_links(live_server_url: str):
    with httpx.Client(base_url=live_server_url, timeout=15.0) as client_a, httpx.Client(
        base_url=live_server_url, timeout=15.0
    ) as client_b, httpx.Client(base_url=live_server_url, timeout=15.0) as anon:
        _, headers_a = _register_and_login(client_a, "owner_iso@example.com", "StrongPass#123", "Owner A")
        _, headers_b = _register_and_login(client_b, "collab_iso@example.com", "StrongPass#123", "Collaborator B")

        # Demo isolation: new account has zero farms & zero mixed demo data
        dash_a = client_a.get("/api/analytics/dashboard").json()
        assert dash_a["total_farms"] == 0
        assert dash_a["includes_demo_data"] is False

        farm_res = client_a.post(
            "/api/farms",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"name": "Shared Study Farm", "region": "Nashik", "country": "India"},
        )
        assert farm_res.status_code == 201
        farm_id = farm_res.json()["id"]

        field_res = client_a.post(
            "/api/fields",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={
                "farm_id": farm_id,
                "name": "Plot B04-B08",
                "crop_type": "Wheat",
                "planting_date": "2026-10-01",
                "boundary": {
                    "type": "Polygon",
                    "coordinates": [[[73.80, 20.01], [73.81, 20.01], [73.81, 20.02], [73.80, 20.02], [73.80, 20.01]]],
                },
            },
        )
        assert field_res.status_code == 201
        field_id = field_res.json()["id"]

        # Share as viewer -> User B can read, cannot upload or modify
        share_res = client_a.post(
            f"/api/farms/{farm_id}/shares",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"user_email": "collab_iso@example.com", "role": "viewer"},
        )
        assert share_res.status_code == 201
        share_id = share_res.json()["id"]
        assert client_b.get(f"/api/farms/{farm_id}").status_code == 200

        with tempfile.TemporaryDirectory() as tmp:
            red_p = Path(tmp) / "B04.tif"
            nir_p = Path(tmp) / "B08.tif"
            _create_single_band_geotiff(red_p, 600.0)
            _create_single_band_geotiff(nir_p, 2900.0)

            denied_upload = client_b.post(
                "/api/satellite-images/upload-bands",
                headers={"X-CSRF-Token": headers_b["X-CSRF-Token"]},
                data={"field_id": field_id, "acquisition_date": "2026-11-01"},
                files={
                    "red_file": ("B04.tif", red_p.read_bytes(), "image/tiff"),
                    "nir_file": ("B08.tif", nir_p.read_bytes(), "image/tiff"),
                },
            )
            assert denied_upload.status_code == 403

            # Upgrade User B to analyst -> separate Red & NIR band upload succeeds
            client_a.post(
                f"/api/farms/{farm_id}/shares",
                headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
                json={"user_email": "collab_iso@example.com", "role": "analyst"},
            )
            ok_upload = client_b.post(
                "/api/satellite-images/upload-bands",
                headers={"X-CSRF-Token": headers_b["X-CSRF-Token"]},
                data={"field_id": field_id, "acquisition_date": "2026-11-01", "auto_process": "false"},
                files={
                    "red_file": ("B04.tif", red_p.read_bytes(), "image/tiff"),
                    "nir_file": ("B08.tif", nir_p.read_bytes(), "image/tiff"),
                },
            )
            assert ok_upload.status_code == 201, ok_upload.text
            assert ok_upload.json()["acquisition_mode"] == "manual_separate_bands"

        # Revoke share -> User B loses access immediately
        del_share = client_a.delete(
            f"/api/farms/{farm_id}/shares/{share_id}",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
        )
        assert del_share.status_code == 204
        assert client_b.get(f"/api/farms/{farm_id}").status_code == 403

        # Public read-only link: no owner PII exposed, revocable
        pub_res = client_a.post(
            f"/api/farms/{farm_id}/public-links",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"label": "Public Review", "expires_in_days": 7},
        )
        assert pub_res.status_code == 201
        link_id = pub_res.json()["id"]
        raw_tok = pub_res.json()["share_token"]

        pub_view = anon.get(f"/api/public/shared/{raw_tok}")
        assert pub_view.status_code == 200
        body_text = pub_view.text
        assert "Shared Study Farm" in body_text
        assert "owner_iso@example.com" not in body_text
        assert "Owner A" not in body_text

        # Revoke public link
        assert (
            client_a.delete(
                f"/api/farms/{farm_id}/public-links/{link_id}",
                headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            ).status_code
            == 204
        )
        assert anon.get(f"/api/public/shared/{raw_tok}").status_code == 404


def test_idor_rbac_csrf_upload_and_end_to_end_pipeline(live_server_url: str):
    with httpx.Client(base_url=live_server_url, timeout=15.0) as client_a, httpx.Client(
        base_url=live_server_url, timeout=15.0
    ) as client_b:
        _, headers_a = _register_and_login(client_a, "usera@example.com", "StrongPass#123", "User A")
        _, headers_b = _register_and_login(client_b, "userb@example.com", "StrongPass#123", "User B")

        # 1. Cookie CSRF check: POST using cookies WITHOUT X-CSRF-Token must fail with 403
        csrf_fail = client_a.post(
            "/api/farms",
            json={"name": "No CSRF Farm", "region": "Pune", "country": "India"},
        )
        assert csrf_fail.status_code == 403

        # 2. RBAC check: non-admin analyst cannot access /api/admin/users
        admin_denied = client_a.get("/api/admin/users")
        assert admin_denied.status_code == 403

        # 3. User A creates Farm and Field
        farm_res = client_a.post(
            "/api/farms",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"name": "Alpha Farm", "region": "Nashik", "country": "India"},
        )
        assert farm_res.status_code == 201, farm_res.text
        farm_id = farm_res.json()["id"]

        field_res = client_a.post(
            "/api/fields",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={
                "farm_id": farm_id,
                "name": "Alpha Plot 1",
                "crop_type": "Soybean",
                "boundary": {
                    "type": "Polygon",
                    "coordinates": [[[73.80, 20.01], [73.81, 20.01], [73.81, 20.02], [73.80, 20.02], [73.80, 20.01]]],
                },
            },
        )
        assert field_res.status_code == 201, field_res.text
        field_id = field_res.json()["id"]

        # 4. IDOR check: User B cannot read, update, or delete User A's private farm/field
        assert client_b.get(f"/api/farms/{farm_id}").status_code == 403
        assert (
            client_b.patch(
                f"/api/farms/{farm_id}",
                headers={"X-CSRF-Token": headers_b["X-CSRF-Token"]},
                json={"name": "Hijacked"},
            ).status_code
            == 403
        )
        assert (
            client_b.delete(
                f"/api/fields/{field_id}",
                headers={"X-CSRF-Token": headers_b["X-CSRF-Token"]},
            ).status_code
            == 403
        )

        # 5. Malicious / non-TIFF upload rejection
        bad_exe = client_a.post(
            "/api/satellite-images/upload",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            data={"field_id": field_id, "acquisition_date": "2026-10-15"},
            files={"file": ("malware.tif", b"MZ\x90\x00\x03\x00\x00\x00not_a_tiff", "image/tiff")},
        )
        assert bad_exe.status_code == 400

        bad_ext = client_a.post(
            "/api/satellite-images/upload",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            data={"field_id": field_id, "acquisition_date": "2026-10-15"},
            files={"file": ("payload.sh", b"#!/bin/sh\necho hi", "text/plain")},
        )
        assert bad_ext.status_code == 400

        # 6. Valid 4-band GeoTIFF upload + processing job + PDF/CSV report download
        with tempfile.TemporaryDirectory() as tmp:
            tif_path = Path(tmp) / "valid_scene.tif"
            _create_temp_geotiff(tif_path, bands=4)
            up_res = client_a.post(
                "/api/satellite-images/upload",
                headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
                data={"field_id": field_id, "acquisition_date": "2026-10-15", "source_sensor": "Sentinel-2 L2A"},
                files={"file": ("valid_scene.tif", tif_path.read_bytes(), "image/tiff")},
            )
            assert up_res.status_code == 201, up_res.text
            img_id = up_res.json()["id"]

        job_res = client_a.post(
            "/api/processing-jobs",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"satellite_image_id": img_id, "red_band": 3, "nir_band": 4},
        )
        assert job_res.status_code == 202, job_res.text
        job_id = job_res.json()["id"]

        for _ in range(30):
            poll = client_a.get(f"/api/processing-jobs/{job_id}").json()
            if poll["status"] in ("completed", "failed"):
                break
            time.sleep(0.2)
        assert poll["status"] == "completed", poll

        # Verify NDVI and Segmentation results exist and overlays load
        ndvi_list = client_a.get(f"/api/ndvi?field_id={field_id}").json()
        assert len(ndvi_list) >= 1
        assert ndvi_list[0]["is_available"] is True
        overlay_png = client_a.get(ndvi_list[0]["overlay_url"])
        assert overlay_png.status_code == 200
        assert overlay_png.content.startswith(b"\x89PNG")

        # Verify True-Color / False-Color previews & access control
        tc_res = client_a.get(f"/api/satellite-images/{img_id}/preview?composite=true_color")
        assert tc_res.status_code == 200
        assert tc_res.content.startswith(b"\x89PNG")
        fc_res = client_a.get(f"/api/satellite-images/{img_id}/preview?composite=false_color")
        assert fc_res.status_code == 200
        assert fc_res.content.startswith(b"\x89PNG")
        assert client_b.get(f"/api/satellite-images/{img_id}/preview?composite=true_color").status_code == 403

        # Verify model-info endpoint transparency
        model_info = client_a.get("/api/segmentation/model-info")
        assert model_info.status_code == 200
        assert "architecture" in model_info.json()
        assert len(model_info.json()["limitations"]) >= 1

        # Create & export PDF and CSV reports
        rep_res = client_a.post(
            "/api/reports",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"field_id": field_id, "job_id": job_id, "title": "Integration Verification Report"},
        )
        assert rep_res.status_code == 201
        rep_id = rep_res.json()["id"]
        pdf_res = client_a.get(f"/api/reports/{rep_id}/pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF")
        csv_res = client_a.get(f"/api/reports/{rep_id}/csv")
        assert csv_res.status_code == 200
        assert b"Integration Verification Report" in csv_res.content


def test_location_detect_isolation_and_matching(live_server_url: str):
    with httpx.Client(base_url=live_server_url, timeout=15.0) as client_a, httpx.Client(
        base_url=live_server_url, timeout=15.0
    ) as client_b, httpx.Client(base_url=live_server_url, timeout=15.0) as anon:
        # Unauthenticated request rejected
        anon_res = anon.post(
            "/api/location/detect",
            json={"latitude": 30.9, "longitude": 75.85, "accuracy": 12.5},
        )
        assert anon_res.status_code == 401

        _, headers_a = _register_and_login(client_a, "loc_a@example.com", "StrongPass#123", "Loc User A")
        _, headers_b = _register_and_login(client_b, "loc_b@example.com", "StrongPass#123", "Loc User B")

        # Create a private farm & field for User A
        farm_res = client_a.post(
            "/api/farms",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"name": "GPS Farm", "region": "Ludhiana", "country": "India"},
        )
        assert farm_res.status_code == 201
        farm_id = farm_res.json()["id"]

        field_res = client_a.post(
            "/api/fields",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={
                "farm_id": farm_id,
                "name": "GPS Wheat Plot",
                "crop_type": "Wheat",
                "boundary": {
                    "type": "Polygon",
                    "coordinates": [[[75.80, 30.88], [75.82, 30.88], [75.82, 30.90], [75.80, 30.90], [75.80, 30.88]]],
                },
            },
        )
        assert field_res.status_code == 201
        field_id = field_res.json()["id"]

        # Out-of-range latitude rejected
        bad_res = client_a.post(
            "/api/location/detect",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"latitude": 99.0, "longitude": 75.81, "accuracy": 10.0},
        )
        assert bad_res.status_code == 422

        # Inside field boundary for User A
        inside_res = client_a.post(
            "/api/location/detect",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"latitude": 30.89, "longitude": 75.81, "accuracy": 8.4},
        )
        assert inside_res.status_code == 200, inside_res.text
        inside_data = inside_res.json()
        assert inside_data["nearest_field"]["field_id"] == field_id
        assert inside_data["nearest_field"]["inside_boundary"] is True
        assert inside_data["nearest_field"]["distance_m"] == 0.0
        assert len(inside_data["containing_fields"]) == 1

        # Outside boundary (~1 km east of eastern edge)
        outside_res = client_a.post(
            "/api/location/detect",
            headers={"X-CSRF-Token": headers_a["X-CSRF-Token"]},
            json={"latitude": 30.89, "longitude": 75.83, "accuracy": 15.0},
        )
        assert outside_res.status_code == 200
        outside_data = outside_res.json()
        assert outside_data["nearest_field"]["inside_boundary"] is False
        assert outside_data["nearest_field"]["distance_m"] > 500.0
        assert outside_data["containing_fields"] == []

        # Resource isolation: User B does not see User A's private field
        b_res = client_b.post(
            "/api/location/detect",
            headers={"X-CSRF-Token": headers_b["X-CSRF-Token"]},
            json={"latitude": 30.89, "longitude": 75.81, "accuracy": 5.0},
        )
        assert b_res.status_code == 200
        assert b_res.json()["nearest_field"] is None
        assert b_res.json()["containing_fields"] == []
