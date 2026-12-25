# Dolby Digital 5.1 over ARC on TCL QM6K and Pioneer VSX-522

This fix stores a Pioneer-specific HDMI compatibility rule on the TCL. After a one-time ADB setup, the TV applies the rule at startup without a computer. The fix was verified on a QM6K with device code `G08`, Android TV 14, and build `UTT2.250416.001 AU04`.

## Install

1. Connect the VSX-522's HDMI OUT to the TCL's ARC/eARC port. Enable HDMI control and ARC on the receiver. On the TCL, select **ARC/eARC** for audio output and **Passthrough** for digital audio.
2. Install [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) and Python 3.8 or later on your computer. Enable ADB debugging on your own TV and connect using the address and port it shows. If your TV requires pairing, pair it before connecting.
3. Download or clone this repository. In its directory, run the commands below. Replace `TV_ADDRESS:PORT` with the TV's actual ADB endpoint. If it is already connected, use its exact serial from `adb devices`.

   ```sh
   adb connect TV_ADDRESS:PORT
   adb devices
   python3 arc_fix.py install --serial TV_ADDRESS:PORT
   adb -s TV_ADDRESS:PORT reboot
   ```

   Run the reboot after the installer reports that it saved and verified the profile. The installer checks the TV device code and Pioneer identity before writing and stops if an HDMI test setting already exists.

4. After the TV restarts, wait for the Pioneer to be recognised. Play a known **Dolby Digital (AC-3) 5.1** track, select **AUTO SURROUND** on the Pioneer, and confirm its Dolby Digital indicator and surround channels. On Apple TV, use **Settings → Video and Audio → Audio Format → Change Format → Dolby Digital 5.1**. For Plex on the TV, select an AC-3 5.1 track or use a client/server configuration that sends AC-3 5.1. This rule advertises AC-3 and stereo PCM.

To inspect the TV-side status while ADB is available:

```sh
python3 arc_fix.py status --serial TV_ADDRESS:PORT
```

Look for an active ARC link and the AC-3 descriptor. You can disable ADB after verifying playback.

## Root cause

ARC was established. The VSX-522's CEC response to **Request Short Audio Descriptor** contained these bytes:

```text
50:A3:02:02:02:02:10:00:07:15:07
```

The TCL parsed the payload as three descriptors, `02 02 02`, `02 10 00`, and `07 15 07`. All three decoded as reserved formats. The TV's ARC audio policy exposed no AC-3 profile and negotiated stereo PCM. A known six-channel AC-3 input reproduced the fallback with Passthrough selected.

## What the fix changes

The TV's diagnostic command can apply a corrected descriptor list to the running HDMI service:

```sh
adb -s TV_ADDRESS:PORT shell dumpsys hdmi_control set_sad 09:07:07:15:07:50
```

This was the temporary test. `09 07 07` advertises two-channel PCM. `15 07 50` advertises up to six channels of AC-3. The audio logs changed from `ARC(1,PCM)` to `ARC(5,BYPASS)` during the same AC-3 test.

For persistence, the installer saves a profile in Android's global `hdmi_test_config` setting and enables it with `tcl_hdmi_test=1`. The profile matches Pioneer vendor ID `0x00E036` and display name `VSX-522`, including the space-padded name reported by the receiver. It directs TCL's HDMI service to skip the descriptor query for that receiver and supply the corrected fallback list.

The saved profile loaded on a full Android reboot and the TV passed a six-channel AC-3 stream over ARC again. During startup the receiver may briefly report the old capabilities until the TV learns its vendor ID. A physical mains power cycle was not tested. Firmware updates and factory resets can affect the override.

## Roll back

```sh
python3 arc_fix.py uninstall --serial TV_ADDRESS:PORT
adb -s TV_ADDRESS:PORT reboot
```

The installer carries forward the HDMI device compatibility rules, audio defaults and CEC key exclusions exposed by the TV's diagnostics. TCL's test profile takes precedence over its dynamically supplied HDMI configuration while enabled. Roll back to resume using TCL's updates or before switching to another audio system.
