"""Generate a pairing QR in memory. Credentials enter through standard input."""
import base64
import io
import json
import sys

import segno


def pairing_png(url, token, fingerprint):
    payload = json.dumps({"format": "goszakupki-pair-v1", "url": url,
                          "token": token, "sha256": fingerprint}, separators=(",", ":"))
    image = io.BytesIO()
    segno.make_qr(payload, error="m").save(image, kind="png", scale=6, border=4)
    return image.getvalue()


if __name__ == "__main__":
    fields = json.load(sys.stdin)
    print(base64.b64encode(pairing_png(**fields)).decode("ascii"))
