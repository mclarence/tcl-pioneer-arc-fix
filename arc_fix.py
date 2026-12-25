#!/usr/bin/env python3
"""Install or remove the TCL HDMI compatibility rule for a Pioneer VSX-522."""

import argparse
import json
import re
import shlex
import subprocess
import sys

VENDOR = 57398
RECEIVER = "VSX-522"
FALLBACK = [9, 7, 7, 21, 7, 80]
SKIP_QUERY = "SOUNDBAR_DO_NOT_REQUEST_SHORT_AUDIO_DESCRIPTION"
PROFILE = "hdmi_test_config"
ENABLE = "tcl_hdmi_test"


def build_profile(dump):
    config_dump = dump.split("TclHdmiConfig:\n", 1)[1]

    def field(name):
        return re.search(rf"^  {name}:(.*)$", config_dump, re.MULTILINE)[1]

    devices = {}

    def device(vendor, name, kind="AudioSystem"):
        return devices.setdefault(
            (int(vendor), name),
            {"VendorID": int(vendor), "DisplayName": name, "DeviceType": kind},
        )

    def descriptors(name):
        return [int(value, 16) for value in field(name).strip(" []").split()]

    features = field("NonStandardFeatureTable")
    records = re.findall(r"\[([^\]]+)\]\{(\d+),([^}]*)\};", features)
    if len(records) != features.count(";"):
        raise ValueError("Unrecognised TCL HDMI feature table.")
    for feature, vendor, name in records:
        kind = "Playback" if feature.startswith("PLAYBACK_") else "AudioSystem"
        device(vendor, name, kind).setdefault("NonStandardFeature", []).append(feature)

    defaults = field("SoundbarDefaultSAD")
    records = re.findall(r"\[(\d+),([^\]]*)\]\{([^}]*)\};", defaults)
    if len(records) != defaults.count(";"):
        raise ValueError("Unrecognised TCL HDMI audio profile table.")
    for vendor, name, values in records:
        device(vendor, name)["DefaultSAD"] = [
            int(value, 16) for value in values.rstrip(",").split(",")
        ]

    for vendor in field("TrdVendorId").strip(";").split(";"):
        if vendor:
            matching = next(
                (entry for entry in devices.values() if entry["VendorID"] == int(vendor)),
                None,
            )
            if matching is None:
                matching = device(vendor, "")
            matching["isSupportTRD"] = True

    reported_name = re.search(
        rf"vendor_id: {VENDOR} display_name: ({RECEIVER} *) power_status:", dump
    )[1]
    for name in dict.fromkeys((reported_name, RECEIVER)):
        pioneer = device(VENDOR, name)
        features = pioneer.setdefault("NonStandardFeature", [])
        if SKIP_QUERY not in features:
            features.append(SKIP_QUERY)
        pioneer["DefaultSAD"] = FALLBACK

    config = {
        "version": field("mVersion").strip(),
        "enable": field("mEnable").strip() == "true",
        "SourceSwitchingOptimization": field("mSrcSwitchingOpt").strip() == "true",
        "DefaultPassThroughSAD": descriptors("DefaultPassThroughSAD"),
        "DefaultAutoSAD": descriptors("DefaultAutoSAD"),
        "CecKeyCodeUnavailable": [
            int(value) for value in field("CecKeyCodeUnavailable").split(";") if value
        ],
        "HdmiDeviceInfo": list(devices.values()),
    }
    if not config["enable"]:
        raise ValueError("TCL HDMI compatibility is disabled on this TV.")
    return json.dumps([config], separators=(",", ":"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "uninstall"))
    parser.add_argument("--serial", required=True, help="TV serial from adb devices")
    args = parser.parse_args()
    adb = ["adb", "-s", args.serial]

    def shell(*command):
        return subprocess.run(
            [*adb, "shell", shlex.join(command)],
            check=True, text=True, stdout=subprocess.PIPE,
        ).stdout.strip()

    def setting(key):
        return shell("settings", "get", "global", key)

    def put(key, value):
        shell("settings", "put", "global", key, value)
        if setting(key) != value:
            raise ValueError(f"TV did not save {key}.")

    if shell("getprop", "ro.product.device") != "G08":
        raise ValueError("Expected the TCL G08 device used by the tested QM6K.")

    current_profile, enabled = setting(PROFILE), setting(ENABLE)
    if args.action == "status":
        dump = shell("dumpsys", "hdmi_control")
        print(f"TCL startup override enabled: {enabled == '1'}")
        print(f"ARC connected: {'mArcEstablished: true' in dump}")
        for line in dump.splitlines():
            if "[(Linear-PCM" in line or "[(Reserved" in line:
                print(line.strip())
        return

    if args.action == "install":
        if (current_profile, enabled) != ("null", "null"):
            raise ValueError("A TCL HDMI test setting already exists. No settings changed.")
        profile = build_profile(shell("dumpsys", "hdmi_control"))
        try:
            put(PROFILE, profile)
            put(ENABLE, "1")
        except (ValueError, subprocess.CalledProcessError):
            # Both keys were absent before this installation.
            shell("settings", "delete", "global", ENABLE)
            shell("settings", "delete", "global", PROFILE)
            raise
        print("Saved and verified the startup profile. Restart the TV to activate it.")
        return

    # Refuse to remove a different HDMI test setup.
    devices = json.loads(current_profile)[0]["HdmiDeviceInfo"] if enabled == "1" else []
    if not any(
        entry["VendorID"] == VENDOR and entry["DisplayName"] == RECEIVER
        and entry.get("DefaultSAD") == FALLBACK
        and SKIP_QUERY in entry.get("NonStandardFeature", [])
        for entry in devices
    ):
        raise ValueError("The expected VSX-522 startup profile was not found.")
    shell("settings", "delete", "global", ENABLE)
    shell("settings", "delete", "global", PROFILE)
    if (setting(PROFILE), setting(ENABLE)) != ("null", "null"):
        raise ValueError("Could not verify removal of both TCL HDMI settings.")
    print("Removed the startup profile. Restart the TV to restore factory HDMI rules.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, IndexError, KeyError, TypeError, FileNotFoundError,
            subprocess.CalledProcessError) as error:
        print(f"ARC fix: {error or 'Missing expected TCL diagnostics or Pioneer receiver.'}",
              file=sys.stderr)
        sys.exit(1)
