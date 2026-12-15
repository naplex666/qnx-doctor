# QNX Global Hackathon — Analisis (27 Nov 2026, gas Zec 20:22 WIB)

## Quest
- QNX Global Hackathon (Devpost, BlackBerry QNX), pool $50.000
- Tutup: 15 Des 2026 14:00 ET (~16 Des 02:00 WIB). Judging 15–29 Jan 2027, pemenang ~4 Feb 2027.
- Link: https://qnx.devpost.com/ — aturan resmi: https://qnx.devpost.com/rules
- Entry gratis. SDP 8.0 GRATIS via QNX Everywhere (qnx.software). Tanpa hardware (QEMU/Pi 5).
- Indonesia eligible (tidak ada di daftar eksklusi: Brazil, Russia, Crimea, Cuba, Iran, North Korea, OFAC).

## Brief juri (dibaca penuh dari halaman aturan, Section 6)
- Juri: panel manusia (9 nama tertera di halaman Devpost). Aturan bilang proses "may utilize expert panels, peer review, automated AI-driven analysis, or any combination" — TIDAK ada model juri AI yang disebut. Yang ditargetkan = 4 kriteria di bawah.
- Stage One: pass/fail — cocok tema + "reasonably applies the required APIs/SDKs".
- Stage Two: 4 kriteria BOBOT SAMA:
  1. **Technological Implementation** — seberapa baik dibangun + seberapa efektif memakai QNX 8.0; engineering effort nyata, implementasi non-trivial yang genuinely builds for / runs on QNX. INI JUGA TIE-BREAK PERTAMA.
  2. **Design** — produk lengkap dan koheren, bukan sekadar PoC teknis.
  3. **Potential Impact** — kasus kredibel + spesifik menyelesaikan masalah nyata di pasar QNX, dan kenapa fondasi real-time seperti QNX pilihan yang tepat.
  4. **Innovation & AI Creativity** — pemakaian QNX yang kreatif + non-obvious, pemahaman genuine terhadap problem space.
- Bonus: Best Codelab/Tutorial $3.500 (butuh URL codelab); Best Use of QNX-specific Technologies $3.500 (message passing, resource manager, microkernel, boot customization, real-time services, security policies).
- Satu proyek bisa menang 1 Overall + 1 Bonus + 1 Community Choice.
- Juri BOLEH menilai hanya dari deskripsi + gambar + video. Video + deskripsi = bobot besar.
- Verifikasi pemenang: identitas + affidavit; non-US isi W-8BEN (di payout, boleh).

## Top board: BLIND
- Galeri proyek Devpost BELUM dipublikasikan (dicek 27 Nov 20:22 WIB). Tidak ada entry top yang bisa dipelajari — build diarahkan ke kriteria juri (aturan baru Zec 19:59), bukan meniru pola papan peringkat. Mock-judge nanti lawan kriteria + sample project QNX asli.

## Verdict: GO (bersyarat) — jalur Developer Tooling & Host Tools
- Target: Best of Developer Tooling & Host Tools ($4.000; runner-up $2.000) + tembak bonus Best Use of QNX-specific Technologies ($3.500).
- Rute on-target (driver/app di QNX) NO-GO dari VM ini: tanpa QEMU/KVM, RAM 7 GB hampir penuh, nol pengalaman QNX.
- Host tool (Linux) TIDAK butuh boot QNX — cocok dengan kekuatan audit/static analysis kita.
- Proyek host tool diizinkan eksplisit oleh aturan ("a host-based tool ... that builds, tests, analyzes, or otherwise supports software targeting QNX 8.0") dan bukti pemakaian QNX untuk host tool = "output or functionality specifically intended to build, analyze, test, deploy, debug, or manage software for QNX 8.0".

## Produk: QNX Doctor
Static analyzer + build-health checker untuk proyek QNX (CLI + laporan HTML + docs + video demo <3 menit). Harus DALAM-DALAM QNX — bukan linting generik ditempel label QNX.

### Katalog cek (dari dok QNX publik, terverifikasi 27 Nov)
**M — Message passing (sys/neutrino.h):**
- M1 Server WAJIB selalu reply/reject tiap MsgReceive — MsgSend client blokir sampai reply (REPLY-blocked leak kalau lupa MsgReply).
- M2 ChannelCreate() dipanggil SEKALI, bukan per-thread.
- M3 Penanganan unblock: _NTO_CHF_UNBLOCK + notifikasi saat client REPLY-blocked batal (server pegang resource client).
- M4 Priority inheritance: jangan matikan pakai _NTO_CHF_FIXED_PRIORITY tanpa alasan (risiko priority inversion).
- M5 Pasangan destroy/detach: ChannelDestroy / ConnectDetach harus ada.
- M6 Pulse flags: _NTO_CHF_COID_DISCONNECT / DISCONNECT / THREAD_DEATH ditangani; MsgSendPulse priority inheritance flag benar.
- M7 name_attach/name_open: tangani disconnect pulse.
**R — Resource manager (sys/dispatch.h):**
- R1 Lifecycle lengkap: dispatch_create → iofunc_func_init → iofunc_attr_init → resmgr_attach → dispatch_block → dispatch_handler → resmgr_detach → dispatch_destroy.
- R2 Callback read/write bounded validation + enqueue (jangan kerja unbounded di callback).
- R3 Shutdown: stop + wake dispatch loop, tunggu run() return, detach pathname, destroy context.
**B — Build:**
- B1 Buildfile QNX (common.mk / Makefile) ada + benar; target + toolchain disebut; versi QNX di-pin.
- B2 Lisensi open-source terdeteksi; repo publik.
- B3 Makro __QNX__ / __QNXNTO__ dipakai benar untuk kode platform-specific.
**T — Real-time:**
- T1 Konfigurasi priority/scheduling konsisten; timer pakai CLOCK_MONOTONIC; hindari pola yang merusak determinisme.

### Validasi
- Uji checker lawan sample project QNX asli (gitlab.com/qnx + oss.qnx.com) — harus nemu 0 false positive di kode sample yang benar, dan nemu bug yang disuntik di varian yang dirusak.
- Ideal (kalau SDP berhasil diunduh gratis): cek cross-compile qcc beneran. Bukan blocker — static checks + buildfile sudah cukup buat bukti.

### Arah per kriteria juri
- K1 Implementasi: kedalaman QNX di atas (M/R/B/T) + validasi lawan sample asli. Investasi terbesar di sini (tie-break).
- K2 Desain: CLI rapi + laporan HTML + docs + video demo = produk lengkap.
- K3 Impact: deskripsi + video argue masalah nyata — developer QNX kekurangan tooling buat jebakan Neutrino (priority inversion, message-passing misuse, resource-manager bug); tool ini ada KARENA model microkernel/message-passing QNX menciptakan failure mode yang tidak ada di Linux.
- K4 Inovasi: AI-assisted reviewer (Nemotron/Gemini jelaskan temuan dalam istilah QNX) + pemahaman genuine problem space.

## Kepatuhan metode (dicek 27 Nov 20:26 WIB, perintah Zec 20:25 — berlaku tanpa kecuali)
- **ROUTER.md dibaca penuh:** TIDAK ada skill kanonik buat hackathon/QNX/embedded/static-analysis-tool. Terdekat: `find-security-vulnerabilities-in-code` (metodologi checker), `no-bullshit-research` (riset terverifikasi), `generate-video` (video demo), `build-dashboard` (laporan HTML). Dipakai saat build.
- **Kolaborasi API key:** analisis sejauh ini pakai browser search saja (tanpa spend LLM). Build pakai brain-router: Nemotron dulu, Gemini cadangan, Xingchi cadangan kode, Groq JANGAN buat angka final.
- **6 langkah:** Scout ✓ (kompetisi ketemu, galeri blind), Riset ✓ (rules + brief juri + riset teknis QNX), Build 4 Des, Uji (mock-judge lawan kriteria juri + sample project QNX asli), Verifikasi (semua check lolos), Submit & Belajar (3x, terakhir dekat deadline).
- **Mode win + brutal:** rubrik dibaca ✓ (4 kriteria), 2 kandidat + pairwise ✓ (A QNX Doctor menang lawan B QEMU test-runner), submit 3x, tes kayak server (validasi lawan sample QNX asli).

## Verifikasi detail per cek (disisir satu-persatu 1 Des 23:04 WIB, lawan dok resmi QNX 8.0)
Semua cek di bawah terverifikasi ke sumber live (qnx.com/developers/docs/8.0 + referensi resmi). Koreksi + cek baru dicatat.

- **M1 MsgReply — TERKONFIRMASI.** Dok 8.0: "you must eventually reply to each message to allow the sending thread(s) to continue execution" — urutan bebas, tapi tiap pesan WAJIB dibalas; sekali saja per receive; thread harus REPLY-blocked (kalau tidak, ESRCH). Client: SEND-blocked → REPLY-blocked → READY sesudah MsgReply; kalau server mati/hilang, client READY + error. Alternatif: MsgError().
- **M2 ChannelCreate sekali — TERKONFIRMASI.** Dok 8.0: "Typically your program calls ChannelCreate() only once, and all threads block on that channel." Channel milik proses, bukan thread pembuat.
- **M3 _NTO_CHF_UNBLOCK — TERKONFIRMASI, severity High dibenarkan dok.** Dok 8.0: "In most cases, you'll set the _NTO_CHF_UNBLOCK flag" + "it isn't possible to write a reliable server with this flag off, except in very special situations". Tanpa flag, server tidak tahu client sudah unblock (signal/timeout) → kerja sia-sia / resource nyangkut. Dengan flag: client TIDAK bisa unblock sendiri — kernel kirim pulse _PULSE_CODE_UNBLOCK (value = rcvid), server yang putuskan. Resmgr library set flag ini otomatis + sintesis _IO_UNBLOCK; ada DUA handler unblock (connect funcs + io funcs) karena abort bisa terjadi sesudah _IO_OPEN sebelum reply, atau saat I/O. Masalah ini hanya nyata di server multi-thread (single-thread: pesan terserialisasi).
- **M4 _NTO_CHF_FIXED_PRIORITY — TERKONFIRMASI.** Default: priority inheritance (receiver naik ke prioritas pengirim) mencegah priority inversion; kernel juga boost thread yang pernah terima pesan dari channel kalau tidak ada yang menunggu. Flag ini mematikannya + (adaptive partitioning) thread penerima tidak jalan di partisi pengirim. Validasi kuantitatif dari kompetitor (lihat bawah): 378–659 inversi terukur.
- **M5 destroy/detach — TERKONFIRMASI.** ChannelDestroy: server biasanya hancurkan channel sebelum mati; kernel hancurkan otomatis saat proses mati; koneksi client jadi invalid tapi tetap ada sampai client ConnectDetach. name_detach hapus nama + hancurkan channel; NAME_FLAG_DETACH_SAVEDPP = dispatch handle tidak dihancurkan (caller harus dispatch_destroy).
- **M6 pulse disconnect — TERKONFIRMASI + INTI DIPERTAJAM.** _NTO_CHF_DISCONNECT: pulse _PULSE_CODE_DISCONNECT saat SEMUA koneksi dari satu proses client dilepas; server WAJIB ConnectDetach(pulse.scoid) — "Failure to do so leaves an invalid server connection ID that can't be reused. Over time, the server may run out of available IDs." Bug nyata (forum OpenQNX): client diluncurkan berulang → chid naik terus sampai fatal. scoid, chid, dan _NTO_SIDE_CHANNEL coid berbagi ruang ID yang sama. _NTO_CHF_COID_DISCONNECT: pulse _PULSE_CODE_COIDDEATH (value = coid) saat channel server dihancurkan; client harus verifikasi pakai ConnectServerInfo (jebakan stale pulse: client bisa sudah konek ke server BARU sebelum pulse sampai). _NTO_CHF_THREAD_DEATH: pulse _PULSE_CODE_THREADDEATH (value = tid). COID_DISCONNECT dan THREAD_DEATH: cuma satu channel per proses boleh set flag itu. Untuk resmgr, terminasi client terdeteksi via io_close_dup/io_close_ocb/ocb_free.
- **M7 name_attach/name_open — TERKONFIRMASI.** name_attach(NULL,...) panggil dispatch_create + resmgr_attach internal; channel otomatis dapat _NTO_CHF_COID_DISCONNECT + _NTO_CHF_UNBLOCK + _NTO_CHF_DISCONNECT — "you will need to handle the generated pulses correctly." Kalau gns jalan, server terima _IO_CONNECT subtype _IO_CONNECT_OPEN saat name_open — wajib reply EOK. Buffer receive lebih kecil dari struct _pulse → MsgReceive -1, errno EFAULT. Channel publik butuh ability PROCMGR_AID_PUBLIC_CHANNEL; pathname terproteksi butuh PROCMGR_AID_PATHSPACE. Pola tangani pulse: rcvid == 0 → switch (pulse.code).
- **R1 lifecycle resmgr — TERKONFIRMASI.** Urutan persis: dispatch_create → iofunc_func_init → iofunc_attr_init → resmgr_attach → dispatch_block → dispatch_handler → resmgr_detach → dispatch_destroy. Detail: varian dispatch_create_channel(-1, DISPATCH_FLAG_NOLOCK); include <sys/dispatch.h> SESUDAH <sys/iofunc.h> (hindari warning redefinisi); dispatch_context_alloc sebelum loop; resmgr_attr.nparts_max + msg_max_size (umum 2048); _FTYPE_ANY. Shutdown: stop + wake loop, tunggu run() return, detach pathname, destroy context.
- **R2 callback bounded — TERKONFIRMASI (alasan).** Dispatch loop single-thread terserialisasi oleh MsgReceive library (dok resmgr signals resmi) → kerja panjang/blocking di io_read/io_write menghentikan semua client lain. Panduan komunitas: callback lakukan "bounded validation and enqueue work".
- **B1 buildfile — TERKONFIRMASI.** common.mk: 4 baris pertama (QCONFIG=qconfig.mk + include) jangan diubah; lalu INSTALLDIR, PINFO, NAME, EXTRA_INCVPATH. addvariant -i OS membuatnya. Makro dari pathname terbalik: VARIANT1/CPU/OS/SECTION/PROJECT (mis. nto/aarch64le/o.be). Semua Makefile include recurse.mk KECUALI level variant (include common.mk). qcc cross-compile: qcc -Vgcc_ntox86_64.
- **B3 makro — TERKONFIRMASI + KOREKSI.** __QNX__ = target QNX, nilainya versi × 100 (8.0 → 800). **__QNXNTO__ DEPRECATED di SDP 8.0** (manifests 8.0) — pakai __QNX__. Ada juga _QNX_SOURCE (feature-test macro) + QNX_CONFIGURATION env var.
- **T1/T2 clock & timeout — TERKONFIRMASI.** TimerTimeout/timer_timeout: set timeout di blocking state kernel mana pun; one-shot; WAJIB dipanggil tepat sebelum call yang di-timeout; untuk MsgSend pakai _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY; default flags 0 = tanpa timeout. CLOCK_MONOTONIC selalu naik dan tidak bisa diubah — clock yang benar buat timeout/durasi; CLOCK_REALTIME bisa lompat. TIMER_TOLERANCE 0..clock-period butuh ability PROCMGR_AID_HIGH_RESOLUTION_TIMER (7.0.1+).

### Cek BARU (dari sisiran ini — tambahkan ke tool)
- **M8 — MsgReply status jangan negatif.** MsgSend_r() menafsirkan status negatif sebagai errno → client kira error padahal reply sukses. Severity Medium.
- **M9 — Prioritas inherited TIDAK kembali sesudah MsgReply.** Dok 8.0: sesudah server reply, prioritas inherited tetap berlaku sampai diubah eksplisit (pthread_setschedparam/pthread_setschedprio) atau pesan client lain datang. Kerja panjang sesudah reply di prioritas inherited tinggi bisa kelaparan-kan thread lain. Severity Low/Medium.
- **B4 — File .use hilang → make gagal.** Untuk executable, proyek wajib punya file .use (info usage) atau make gagal build. Severity Medium.
- **T2 — MsgSend tanpa TimerTimeout = blokir tanpa batas.** Tanpa timeout, client bisa nunggu selamanya kalau server hidup tapi tidak pernah reply (bug M1 di sisi server). Minta TimerTimeout/timer_timeout sebelum MsgSend (CLOCK_MONOTONIC). Severity Medium.

### Kompetitor yang ketemu (Devpost, sudah submit)
- **ChronoQNX** (devpost.com/software/chronoqnx-deterministic-ipc-scheduling-jitter-profiler): profiler IPC + scheduling jitter deterministik buat QNX 8.0 — host analyzer + workload QEMU, deteksi priority inversion live dari /proc/<pid>/as (DCMD_PROC_INFO/DCMD_PROC_TIDSTATUS). Data terukur: mode normal ChannelCreate(0) p99 332–420 µs, 0 inversi; mode invert _NTO_CHF_FIXED_PRIORITY p99 8,7–9,2 ms, 378–659 inversi. **Diferensiasi QNX Doctor: STATIC source analysis (nemu bug di source SEBELUM runtime) vs ChronoQNX DYNAMIC runtime profiling; cakupan lebih luas (resmgr lifecycle, buildfile, reply-guarantee, disconnect handling) + penjelasan AI-assisted.** M4 ter-validasi kuantitatif oleh data mereka — pakai angka ini di deskripsi submit (dengan atribusi).

## Build v1 SELESAI (1 Des 2026 ~23:30 WIB, gas Zec "Gas aja sekarang")

- Tool: `python3 -m qnx_doctor <dir>` — Python 3 stdlib-only, tanpa network.
- 18 cek: M1–M9, R1–R3, B1–B4, T1–T2 (termasuk cek baru M8/M9/B4/T2, M6
  dipertajam, B3 dikoreksi `__QNXNTO__` deprecated, M3 severity High).
- Verifikasi (VALIDATION.md): clean fixture 0 temuan; vulnerable fixture 29
  temuan, semua 18 aturan kena; sample QNX asli rpi-mailbox + rpi-gpio
  (gitlab.com/qnx) 0 temuan; JSON + HTML terverifikasi; test suite 7/7 lolos.
- README membedakan vs ChronoQNX (static vs dynamic) + kutip data mereka
  (378–659 inversi vs 0) dengan atribusi.
- BELUM: repo GitHub, video demo, submit Devpost — urusan parent.

## Rencana build
- Mulai ~4 Des 2026 (sesudah batch DoraHacks), tutup 16 Des 02:00 WIB → ~12 hari.
- Mode brutal: 2 kandidat (A: QNX Doctor analyzer — menang; B: QEMU test-runner — kalah, rapuh di VM) — sudah diputuskan, A yang dibangun.
- 6 langkah + aturan utama + kolaborasi API key (Nemotron dulu, Gemini cadangan, Xingchi cadangan kode, Groq jangan buat angka final).
- Submit: repo publik GitHub + lisensi OSS + deskripsi + video YouTube <3 menit (channel Pojok Kanan) + instruksi build/run (versi QNX, target, toolchain) + kategori Developer Tooling & Host Tools.
- Submit 3x (terakhir dekat deadline), tes kayak server.

## Mock-judge (1 Des 23:2x WIB, reviewer Gemini — Nemotron timeout 60 dtk)
Penilai: Gemini (cadangan, karena panggilan Nemotron timeout). Board Devpost blind, jadi mock-judge lawan 4 kriteria juri resmi + bonus.

| Kriteria | Skor | Alasan |
|---|---|---|
| Stage One (pass/fail) | PASS | Cocok tema Developer Tooling, langsung target API/SDK QNX 8.0 |
| 1. Technological Implementation | 8/10 | 18 aturan presisi khas QNX 8.0, stdlib-only, 0 FP di sample asli |
| 2. Design | 7/10 | Produk lengkap (CLI + JSON + HTML + README + tes), tapi CLI tanpa UI visual |
| 3. Potential Impact | 7/10 | Masalah nyata (bug sunyi QNX), pasar terbatas ke dev C/C++ QNX 8.0 |
| 4. Innovation & AI Creativity | 5/10 | Analisis statis deterministik — tanpa komponen AI/ML |
| **Total** | **27/40** | |

Bonus Best Use of QNX-specific Technologies: peluang KUAT (message passing, resource manager, connection management, real-time timer — bukan linting generik).

Kelemahan top-3 + respons:
1. **Pattern matching tanpa AST rapuh** (makro/multi-file) → respons: DI LUAR SCOPE v1. Matching konservatif + 0 FP di sample resmi; libclang = kerja v2.
2. **Rule set hardcoded, tidak bisa custom** → respons: v2 (YAML custom rules). Bukan blocker submit #1.
3. **Tidak terintegrasi ke lifecycle build** → DIPERBAIKI 1 Des 23:2x: README sekarang punya seksi "Integrate into your build" (target `check` buat Momentics Makefile + CMake, PYTHONPATH) — terverifikasi: `make check` exit 0 di fixture bersih, gagal di fixture rentan.
K4 jujur diakui: tidak ada komponen AI di tool. Narasi submit yang jujur: kecerdasan tool = katalog 18 jebakan QNX yang disarikan dari dok resmi 8.0 (riset mendalam, bukan pola generik) — bukan klaim AI palsu.

## SUBMIT #1 TERKIRIM + TERVERIFIKASI (2 Des 2026 00:04–00:09 WIB)
- Project: https://devpost.com/software/qnx-doctor-eaubz5 — status SUBMITTED (draft 1329548), halaman proyek dicek live (deskripsi lengkap + repo + Published 2026-12-01T12:04:20-05:00).
- Video: https://youtu.be/7MpOwgrTzRQ (Public, Pojok Kanan, 2:20) ter-embed di halaman proyek.
- Kategori: Developer Tooling & Host Tools. Repo: https://github.com/naplex666/qnx-doctor (public, Apache-2.0).
- Registrasi dijawab dari fakta: solo / No, never QNX / Hobbyist / None RT-embedded / Competition; setuju eligibility + Official Rules.
- Additional info: Individual, Indonesia, New, N/A, Not sure, A lot, AI tools "Muse (Meta's personal AI agent) for research, implementation and verification; Gemini as an independent mock-judge reviewer.", 3 pernyataan dicentang.
- Bonus: form Devpost TIDAK menyediakan field opt-in terpisah untuk Best Use of QNX-specific Technologies maupun Best Codelab/Tutorial — tidak ada yang dicentang; bonus dinilai juri dari entrinya.
- Sisa (win mode): resubmit #2/#3 dekat deadline 16 Des 02:00 WIB sesudah review + perbaikan v2 (kandidat: YAML custom rules, AST). Judging 15–29 Jan 2027, pemenang ~4 Feb 2027.

## v1.1.0 + RESUBMIT #2 (14 Des 2026)
- Mock-judge kelemahan #2 (rule hardcoded) DIPERBAIKI: YAML custom rules
  (`--rules` / auto-load `qnx-doctor.yaml`, parser subset stdlib-only),
  `disable: [...]`, suppression `qnx-doctor: ignore RULE`, `--list-rules`.
  Tanpa komponen AI palsu; stdlib-only + no-network tetap.
- Verifikasi: clean 0 exit 0, vulnerable 29 (7H/18M/4L) semua 18 rule exit 1,
  clean+example rules 0, vulnerable+example 30 (29+X2), JSON+HTML OK,
  test suite 12 (11 lolos, 1 skip sample tidak checkout di run pagi itu —
  digantikan verifikasi final 15 Des di bawah).

## Verifikasi final + SUBMIT #3 (15 Des 2026)
- Verifikasi ulang tuntas: clean 0 exit 0; vulnerable 29 (7H/18M/4L,
  semua 18 rule) exit 1; clean+example YAML 0, vulnerable+example 30
  (29+X2); sample resmi rpi-mailbox + rpi-gpio (clone segar dari
  gitlab.com/qnx/projects) 0 temuan masing-masing; JSON + HTML jalan
  (HTML 20.000 byte, 0 referensi eksternal); test suite **12/12 lolos,
  tanpa skip**.
- Catatan basi (tes 11+1 skip) di README/VALIDATION/ANALYSIS diperbaiki
  ke hasil final ini sebelum submit #3.
