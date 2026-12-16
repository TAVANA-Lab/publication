# TAVANA Publication | زیرساخت انتشار توانا

Canonical registry: [research/releases.json](https://github.com/TAVANA-Lab/research/blob/main/releases.json). Update only after a release is authorized and its remote revision verified. The registry is the single source for bilingual release listings.

## Catalog synchronization

Python 3.10+, authenticated GitHub CLI. Default is dry-run; use `--apply` to write public presentation surfaces.

```sh
python sync_catalog.py --platform github
python sync_catalog.py --platform github --apply
python sync_catalog.py --platform github
```

Optional HF mode: install the official SDK (`pip install huggingface_hub`), configure an authorized token with the official authentication mechanism, then run `--platform hf` or `--platform all`, dry-run before apply. HF SDK mode has not yet been end-to-end validated; current HF deployment used the same renderer and the authenticated connector. Keep credentials outside the repository. Writes are sequential and not an atomic cross-platform transaction; rerun after resolving a partial failure. Only managed release blocks are changed after initial migration. The catalog schema currently supports research report pairs on HF datasets and GitHub; model-only and arbitrary artifact types are not yet supported. Do not treat status metadata validation as scientific validation.

## فارسی

رجیستری مخزن research مرجع واحد انتشارهاست. اسکریپت sync_catalog.py فهرست دوزبانه انتشارها را تولید و همگام می‌کند. ابتدا اجرای بدون تغییر و سپس --apply؛ بازخوانی خروجی و اجرای مجدد برای بررسی عدم تغییر. مسیر GitHub با داده واقعی آزموده شده است. مسیر HF فعلاً با همان مولد و Connector اجرا شده و حالت SDK هنوز پذیرش نهایی نشده است. این ابزار داده، وزن مدل یا نتایج پژوهشی را تغییر نمی‌دهد و انتشار علمی جدید را به‌تنهایی انجام نمی‌دهد.

No additional reuse license is declared for this repository yet. / مجوز بازاستفاده هنوز تعیین نشده است.

Official references: [GitHub CLI](https://cli.github.com/manual/gh_api), [HF SDK](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api).

## Publication queue v0.2 / صف انتشار نسخه ۰٫۲

See [bilingual publication workflow](PUBLICATION-WORKFLOW.md). The owner-approved publication path and queue worker extend the existing staging and catalog utilities. No new public release is implied by installing these tools.

راهنمای دوزبانه گردش انتشار و موتور صف خصوصی در سند پیوندشده قرار دارد. نصب ابزارها به معنای انتشار محصول پژوهشی جدید نیست.
