# Catalog reference photos (AI-56)

Optional reference photos the Inspector sends to the vision model before the buyer's delivery photos
("image 1 is REFERENCE, images 2..n are DELIVERY"). They also feed the AI-59 photo-reuse check: a delivery
photo whose perceptual hash is within Hamming distance 5 of a reference photo gets the fraud signal
`catalog_photo_reuse:<product_id>` (order goes to a human).

How to add one:

1. Put the file here, named after the product: `A-101.jpg` (jpg, png or webp; long edge <= 1024 px,
   EXIF stripped, under 300 KB).
2. Add `"image": "images/A-101.jpg"` to that product in `../merchant_<x>.json`.
3. Add a row to `SOURCES.md` (who took it, license).

Rules:

- Only photos the team took (or files with a license that allows a public repo). No people, no brand
  logos as the subject, no personal data.
- Shoot on a plain white background, front-facing. Shoot demo delivery photos somewhere else and from other
  angles, otherwise the catalog-reuse check fires on honest photos.
- The path must stay inside this folder; anything else (absolute paths, `..`, URLs) is ignored.
- The `image` field is never exposed through the merchant MCP (`get_product`, `search_products`): only the
  Inspector reads it. In a real marketplace a merchant-supplied reference is attacker-controlled; in this
  demo the catalog is local and trusted.
- The catalog products are fictional, so a reference is a stand-in photo of a similar real item: it helps with
  class, color and ports, not with brand-model details that are not visible.

No file here means text-only inspection (model and color from the catalog), exactly as before.
