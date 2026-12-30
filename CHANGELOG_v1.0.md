# Changelog — Kriwil AI v1.0.0-rc1

## Agent planning & execution
- Menambahkan klasifikasi kelayakan rencana: `supported`, `partial`, dan `unsupported`.
- Status all-manual kini `manual_required` dan tidak meminta approval yang tidak akan menjalankan apa pun.
- Status rencana campuran kini `pending_approval_partial`; langkah manual tetap ditandai, sedangkan langkah yang didukung dapat dijalankan setelah approval.
- Executor memvalidasi ulang tool dan argumen pada saat eksekusi.
- Hasil diagnostik `ok: false` tidak lagi salah ditandai completed.
- Menambahkan ringkasan eksekusi dan catatan pemulihan dependensi.
- Langkah dependen diblokir setelah kegagalan; langkah independen tetap dievaluasi.

## Workspace tools
- Menambahkan `workspace_list_files` dan `workspace_read_file`.
- Menambahkan `workspace_write_file` dengan approval wajib, SHA-256 compare-before-write, atomic replace, dan backup otomatis.
- Menambahkan `workspace_compile_python`, `workspace_run_tests`, dan `workspace_git_status`.
- Tidak menyediakan shell bebas.
- Membatasi file/path, menolak traversal dan symbolic link, serta menyembunyikan direktori dan file sensitif.
- Menambahkan perintah `/workspace` untuk melihat workspace root dan file yang diizinkan.

## Privacy & planning context
- Snapshot source code memakai route planning lokal melalui Ollama secara default.
- Cloud planning untuk konteks file hanya dapat digunakan dengan opt-in `KRIWIL_ALLOW_CLOUD_WORKSPACE_CONTEXT=true`.
- Hasil tool dari rencana sebelumnya dapat digunakan sebagai konteks rencana berikutnya.
- Memperbesar token budget planning menjadi 4096.

## Project packaging
- Mengisi `config.py` untuk metadata versi dan batas konfigurasi.
- Menambahkan `requirements.txt` dan dokumentasi instalasi/penggunaan.
- Database utama, `.env`, `.gitignore`, `.venv`, dan metadata `.git` tidak disertakan dalam paket rilis.

## Validation
- 70 unit test lulus, termasuk integrasi penulisan workspace yang hanya berlaku setelah approval.
- Migrasi diuji pada salinan database yang ada di arsip; jumlah baris dan integritas tetap terjaga.
- Provider API langsung dan pengalaman CLI di komputer pengguna masih memerlukan uji penerimaan.
