"""python3 -m pytest test/test_colors.py  (or: python3 test/test_colors.py)"""
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import colors as C


def test_calibration_recovers_a_different_camera():
    with tempfile.TemporaryDirectory() as d:
        photo = Path(d) / "fake.jpg"
        truth = C.fake_caltest(photo)                 # camera that is NOT the model
        cam = C.CalibratedCamera(C.measure(photo))
        targets = [C.hex_rgb(c["rgb"]) for c in json.loads(C.COLORS.read_text())["colors"]]
        worst_cal = worst_model = 0
        for t in targets:
            f_cal, _ = C.solve(cam, t)
            f_mod, _ = C.solve(C.ModelCamera(), t)
            worst_cal = max(worst_cal, C.delta_e(truth.predict(f_cal), t))
            worst_mod = C.delta_e(truth.predict(f_mod), t)
            worst_model = max(worst_model, worst_mod)
        print(f"on the 'real' camera: calibrated worst dE={worst_cal:.1f}, uncalibrated worst dE={worst_model:.1f}")
        assert worst_cal < 4, worst_cal
        assert worst_cal < worst_model


def test_rejects_non_caltest_photo():
    from PIL import Image
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "grey.jpg"
        Image.new("RGB", (3264, 2448), (100, 100, 100)).save(p)
        try:
            C.measure(p)
        except SystemExit as e:
            assert "CALTEST" in str(e)
        else:
            raise AssertionError("should refuse")


if __name__ == "__main__":
    test_calibration_recovers_a_different_camera(); test_rejects_non_caltest_photo(); print("ok")
