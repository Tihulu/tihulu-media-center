// SPDX-License-Identifier: GPL-2.0-or-later
//! Binary integration tests: spawn the real bridge process and speak the
//! line protocol over its stdin/stdout. No models, no files, no network.
//!
//! Every case asserts that a fresh process was spawned via
//! `CARGO_BIN_EXE_` and exited cleanly on EOF.

use std::io::{Read, Write};
use std::process::{Command, Stdio};
use std::thread;

/// Send a script to the bridge binary and collect one response line per
/// request. The input is written from a thread so a large script cannot
/// deadlock against a full stdout pipe.
fn exchange(script: &str) -> (Vec<String>, bool) {
    let mut child = Command::new(env!("CARGO_BIN_EXE_tihulu-playback-bridge"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("spawn bridge binary");
    let stdin = child.stdin.take().expect("stdin piped");
    let payload = script.as_bytes().to_vec();
    let writer = thread::spawn(move || {
        let mut stdin = stdin;
        stdin.write_all(&payload).and_then(|()| stdin.flush())
    });
    let mut output = String::new();
    child
        .stdout
        .take()
        .expect("stdout piped")
        .read_to_string(&mut output)
        .expect("read stdout");
    let write_ok = writer.join().expect("writer thread").is_ok();
    let status = child.wait().expect("wait bridge");
    let lines: Vec<String> = output.lines().map(str::to_string).collect();
    (lines, write_ok && status.success())
}

fn script(lines: &[&str]) -> String {
    let mut text = lines.join("\n");
    text.push('\n');
    text
}

fn assert_ok(line: &str) {
    assert!(line.contains("\"ok\":true"), "expected success: {line}");
}

fn assert_error(line: &str, code: &str) {
    assert!(
        line.contains(&format!("\"error\":\"{code}\"")),
        "expected error {code}: {line}"
    );
    assert!(line.contains("\"ok\":false"), "must be ok:false: {line}");
}

#[test]
fn valid_command_sequence_and_u64_precision() {
    // u64::MAX media id and u32::MAX request id must survive verbatim in
    // the JSON decimal strings.
    let (lines, clean) = exchange(&script(&[
        "4294967295\topen\t18446744073709551615",
        "2\tplay",
        "3\tstart_analysis",
        "4\tposition\t9000",
        "5\tstate",
        // Current identity (media u64::MAX, epoch 1, revision 0,
        // generation 2 after open and StartAnalysis), covering interval.
        "6\tack\t18446744073709551615\t1\t0\t2\t9000\t14000",
        "7\tstate",
    ]));
    assert!(clean, "bridge must exit cleanly on EOF");
    assert_eq!(lines.len(), 7, "one response per request");
    assert!(lines[0].contains("\"request_id\":\"4294967295\""));
    assert!(lines[0].contains("\"media\":\"18446744073709551615\""));
    assert!(lines[0].contains("\"state\":\"idle\""));
    assert!(lines[1].contains("\"state\":\"playing\""));
    // start_analysis: pause requested, state analysis_held.
    assert!(lines[2].contains("\"state\":\"analysis_held\""));
    assert!(lines[2].contains("\"pause\":true"));
    assert!(lines[2].contains("\"generation\":\"2\""));
    // position: no actions, and the epoch stays where open left it.
    assert!(lines[3].contains("\"epoch\":\"1\""));
    assert!(lines[3].contains("\"playhead_ms\":\"9000\""));
    // ack accepted: release requested, playing again.
    assert_ok(&lines[5]);
    assert!(lines[5].contains("\"resume\":true"));
    assert!(lines[5].contains("\"state\":\"playing\""));
    assert!(lines[6].contains("\"generation\":\"2\""));
    // Every response carries the full fixed key set.
    for line in &lines {
        for key in [
            "\"ok\":",
            "\"request_id\":",
            "\"error\":",
            "\"state\":",
            "\"media\":",
            "\"epoch\":",
            "\"revision\":",
            "\"generation\":",
            "\"playhead_ms\":",
            "\"exhausted\":",
            "\"actions\":",
            "\"pause\":",
            "\"resume\":",
            "\"cancel_analysis\":",
            "\"clear_cues\":",
        ] {
            assert!(line.contains(key), "missing {key} in {line}");
        }
    }
}

#[test]
fn malformed_commands_are_rejected_per_request() {
    let (lines, clean) = exchange(&script(&[
        "not-a-number\tplay",
        "\tplay",
        "play",
        "1\tfrobnicate",
        "1\topen",
        "1\topen\t5\t6",
        "1\tposition\t-5",
        "1\tseek\tnotanumber",
        "1\tack\t1\t2",
        "",
        "1\topen\t99999999999999999999999", // u64 overflow
        "1\tstate",
    ]));
    assert!(
        clean,
        "bridge must survive malformed input and exit cleanly"
    );
    assert_eq!(lines.len(), 12, "one response per request, even malformed");
    assert_error(&lines[0], "bad_request"); // unparsable request id
    assert_error(&lines[1], "bad_request"); // empty request id
    assert_error(&lines[2], "bad_request"); // no command field
    assert_error(&lines[3], "unknown_command");
    assert_error(&lines[4], "bad_request"); // missing arg
    assert_error(&lines[5], "bad_request"); // extra arg
    assert_error(&lines[6], "invalid_position"); // negative
    assert_error(&lines[7], "invalid_position"); // not a number
    assert_error(&lines[8], "bad_request"); // ack arity
    assert_error(&lines[9], "bad_request"); // empty line
    assert_error(&lines[10], "bad_request"); // overflow
                                             // The bridge still works afterwards.
    assert_ok(&lines[11]);
    assert!(lines[11].contains("\"state\":\"idle\""));
}

#[test]
fn overlong_line_is_rejected_and_drained() {
    // One line far beyond the cap, then a valid request on the next line:
    // the drain must not swallow or corrupt it.
    let mut text = "1\t".to_string();
    text.push_str(&"0".repeat(5000));
    text.push('\n');
    text.push_str("2\tstate\n");
    let (lines, clean) = exchange(&text);
    assert!(clean);
    assert_eq!(
        lines.len(),
        2,
        "exactly the overlong line plus the next one"
    );
    assert_error(&lines[0], "line_too_long");
    assert_ok(&lines[1]);
    assert!(lines[1].contains("\"request_id\":\"2\""));
    // A line of exactly the cap (4096 bytes: 2 header + 4094 digits) is
    // accepted for parsing, not rejected for length.
    let exact = format!("3\t{}", "0".repeat(4094));
    let (lines, clean) = exchange(&script(&[&exact]));
    assert!(clean);
    assert_error(&lines[0], "unknown_command");
    assert!(!lines[0].contains("\"line_too_long\""));
}

#[test]
fn old_generation_ack_is_rejected_after_restart() {
    // Stop AI then Start Analysis advances the generation without changing
    // the epoch: a result stamped with the old generation must be refused.
    let (lines, clean) = exchange(&script(&[
        "1\topen\t7",
        "2\tplay",
        "3\tstart_analysis",
        "4\tposition\t1000",
        "5\tstop_analysis",
        "6\tstart_analysis",
        // Old session generation 2 (hold now carries generation 4 after
        // open->1, StartAnalysis->2, StopAnalysis->3, StartAnalysis->4).
        "7\tack\t7\t1\t0\t2\t1000\t2000",
        "8\tstate",
        // Current generation 4 releases.
        "9\tack\t7\t1\t0\t4\t1000\t2000",
        "10\tstate",
    ]));
    assert!(clean);
    assert_error(&lines[6], "stale_ack");
    assert!(lines[7].contains("\"state\":\"analysis_held\""));
    assert_ok(&lines[8]);
    assert!(lines[8].contains("\"resume\":true"));
    assert!(lines[9].contains("\"state\":\"playing\""));
}

#[test]
fn seek_invalidates_coverage_then_accepts_new_position() {
    let (lines, clean) = exchange(&script(&[
        "1\topen\t7",
        "2\tplay",
        "3\tstart_analysis",
        "4\tseek\t18000",
        // Current identity (generation 2, epoch 2 after open->1 and seek->2)
        // but 0..100 does not cover 18000.
        "5\tack\t7\t2\t0\t2\t0\t100",
        "6\tstate",
        // The interval for the new position releases the hold.
        "7\tack\t7\t2\t0\t2\t18000\t24000",
        "8\tstate",
    ]));
    assert!(clean);
    assert_error(&lines[4], "not_covering");
    assert!(lines[5].contains("\"epoch\":\"2\""));
    assert!(lines[5].contains("\"playhead_ms\":\"18000\""));
    assert!(lines[5].contains("\"state\":\"analysis_held\""));
    assert_ok(&lines[6]);
    assert!(lines[6].contains("\"resume\":true"));
    assert!(lines[7].contains("\"state\":\"playing\""));
}

#[test]
fn manual_pause_during_analysis_is_never_resumed() {
    let (lines, clean) = exchange(&script(&[
        "1\topen\t7",
        "2\tplay",
        "3\tstart_analysis",
        "4\tpause",
        "5\tstate",
        "6\tack\t7\t1\t0\t2\t0\t1000",
        "7\tresume",
    ]));
    assert!(clean);
    assert!(lines[3].contains("\"state\":\"user_paused\""));
    // A valid coverage ACK is accepted but must not resume.
    assert_ok(&lines[5]);
    assert!(lines[5].contains("\"resume\":false"));
    assert!(lines[5].contains("\"state\":\"user_paused\""));
    // Only the explicit user resume restarts playback.
    assert_ok(&lines[6]);
    assert!(lines[6].contains("\"state\":\"playing\""));
}

#[test]
fn stop_ai_releases_owned_pause_only() {
    let (lines, clean) = exchange(&script(&[
        "1\topen\t7",
        "2\tplay",
        "3\tstart_analysis",
        "4\tstop_analysis",
        "5\tstate",
    ]));
    assert!(clean);
    assert!(lines[3].contains("\"resume\":true"));
    assert!(lines[3].contains("\"cancel_analysis\":true"));
    assert!(lines[4].contains("\"state\":\"playing\""));
}

#[test]
fn appearance_never_invalidates_analysis() {
    let (lines, clean) = exchange(&script(&[
        "1\topen\t7",
        "2\tplay",
        "3\tstart_analysis",
        "4\tappearance",
        "5\tposition\t1000",
        "6\tack\t7\t1\t0\t2\t1000\t2000",
    ]));
    assert!(clean);
    // A cosmetic change requests no adapter action at all.
    assert!(lines[3].contains("\"pause\":false"));
    assert!(lines[3].contains("\"resume\":false"));
    assert!(lines[3].contains("\"cancel_analysis\":false"));
    assert!(lines[3].contains("\"clear_cues\":false"));
    // The pending ACK still releases afterwards.
    assert_ok(&lines[5]);
    assert!(lines[5].contains("\"resume\":true"));
}

#[test]
fn duplicate_ack_is_not_pending() {
    let (lines, clean) = exchange(&script(&[
        "1\topen\t7",
        "2\tplay",
        "3\tstart_analysis",
        "4\tack\t7\t1\t0\t2\t0\t1000",
        "5\tack\t7\t1\t0\t2\t0\t1000",
    ]));
    assert!(clean);
    assert_ok(&lines[3]);
    assert_error(&lines[4], "not_pending");
    assert!(lines[4].contains("\"resume\":false"));
}
