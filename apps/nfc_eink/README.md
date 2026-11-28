# DedSec Ink

Open **Apps → NFC → DedSec Ink**. Select **Operator badge…** and the exact panel model once. The app remembers the selection on the microSD card. Hold the display against the Flipper's back, press **Write Operator** once and keep it still until **Badge updated** appears. Back cancels the active write. The artwork is built into the app.

For a personal picture, convert it on the PC. The converter fits the image to the selected panel and preserves its aspect ratio.

```sh
python -m pip install Pillow
python tools/eink_image.py ws213 badge.png badge.eink
```

Copy the resulting file into **SD/nfc_eink/** and select **Choose .eink image…** once. The quick-write item now uses that picture, including after a restart. The file supplies the required panel model. Existing monochrome version 1 files from NFC Eink are also supported.

| Panel family | Supported profiles |
| --- | --- |
| Waveshare NFC-powered monochrome | 2.13″ (`ws213`), 2.7″ (`ws270`), 2.9″ (`ws290`), 4.2″ (`ws420`), 7.5″ 800 × 480 (`ws750`) |
| Good Display with NFC-D1 controller | GDEY0154D67, GDEY0213B74, GDEY029T94, GDEY037T03 |

The app uses the Flipper's internal NFC antenna. Use the exact model and controller indicated on the badge. Colour versions, BLE shelf labels and SPI-only displays use different protocols. The 7.5″ profile needs a 48 KB framebuffer and may report insufficient free memory.

The panel descriptors and write protocols derive from RebornedBrain's NFC Eink at commit `edd3900c30608e9301be85bbe997833e54a1f220`, distributed under GPL-3.0. This version adds the quick-write interface, the built-in Operator image and image preparation for the selected profile. [Upstream source](https://github.com/RebornedBrain/nfc_eink/tree/edd3900c30608e9301be85bbe997833e54a1f220) · [Flipper app catalog](https://lab.flipper.net/apps/nfc_eink) · [License](LICENSE)
