// SPDX-License-Identifier: GPL-2.0-or-later
//! Line-protocol bridge between a host process and [`HoldController`].
//!
//! Pure protocol logic: parsing, bounded line reading, validation and JSON
//! response construction. No threads, no clocks, no filesystem, no network,
//! no OS paths. The binary (this crate's `main`) only feeds stdin and drains
//! stdout.
//!
//! Protocol (one request per line, `\t` separated):
//!
//! ```text
//! <request_id>\t<command>\t<arg>...
//! ```
//!
//! * `request_id` — decimal `u32`, correlation only, echoed verbatim in the
//!   response as a decimal string (never interpreted numerically).
//! * Media positions are non-negative `i64` **media milliseconds**.
//! * `media`, `epoch`, `revision`, `generation` are `u64` tokens whose
//!   precision is preserved by emitting them as JSON decimal strings.
//!
//! | Command | Args | Meaning |
//! | --- | --- | --- |
//! | `open` | 1 opaque `u64` media id | opens/replaces media |
//! | `play` | 0 | start playback of open media |
//! | `pause` | 0 | user pause |
//! | `resume` | 0 | user resume |
//! | `position` | 1 `i64` media ms | ordinary playhead progress (no epoch change) |
//! | `seek` | 1 `i64` media ms | discontinuity: re-arms analysis, invalidates cues |
//! | `start_analysis` | 0 | arm analysis hold |
//! | `stop_analysis` | 0 | stop AI: releases an owned pause only |
//! | `apply` | 1 `u64` revision | processing Apply (restarts analysis) |
//! | `appearance` | 0 | cosmetic change: never invalidates analysis |
//! | `stop` | 0 | stop media |
//! | `state` | 0 | snapshot query, no state change |
//! | `ack` | 6: media, epoch, revision, generation, start, end | coverage acknowledgement |
//!
//! The `ack` line therefore has **eight** tab-separated fields in total
//! (`request_id`, `ack`, then the six arguments). Arity is exact: missing or
//! extra fields are rejected.
//!
//! Responses are single-line JSON objects with a fixed key order. All
//! integer-valued fields are decimal **strings** so `u64` (and `u32`)
//! precision survives a JavaScript/JSON boundary. Only validated decimal
//! tokens are ever echoed; no request text is reflected.

use std::io::{self, BufRead};

use tihulu_playback_core::hold::{AckCoverage, HoldController, Intent, Outcome, PlaybackState};
use tihulu_playback_core::time::{
    AnalysisGeneration, MediaId, MediaMs, PositionEpoch, ProcessingRevision,
};

/// Maximum accepted input line length in bytes, checked **before** the line
/// is buffered. Longer lines are rejected as `line_too_long` and drained to
/// the next newline without being stored, so no unbounded allocation is
/// possible from input.
pub const MAX_LINE_BYTES: usize = 4096;

/// Short, fixed error codes (never contain input or private data).
pub mod codes {
    pub const BAD_REQUEST: &str = "bad_request";
    pub const UNKNOWN_COMMAND: &str = "unknown_command";
    pub const INVALID_UTF8: &str = "invalid_utf8";
    pub const INVALID_POSITION: &str = "invalid_position";
    pub const LINE_TOO_LONG: &str = "line_too_long";
    pub const NOT_PENDING: &str = "not_pending";
    pub const STALE_ACK: &str = "stale_ack";
    pub const INVALID_INTERVAL: &str = "invalid_interval";
    pub const NOT_COVERING: &str = "not_covering";
}

/// Result of a bounded line read.
pub enum LineResult {
    /// One complete line (newline stripped), at most [`MAX_LINE_BYTES`].
    Line(Vec<u8>),
    /// The line exceeded [`MAX_LINE_BYTES`]; it was drained, not stored.
    TooLong,
    /// End of input (a trailing line without newline is still returned).
    Eof,
}

/// Read one line with a hard byte bound.
///
/// Byte-at-a-time reads through the caller's `BufRead` keep the working set
/// bounded by [`MAX_LINE_BYTES`] regardless of how much a peer writes.
pub fn read_bounded_line<R: BufRead>(reader: &mut R) -> io::Result<LineResult> {
    let mut buf: Vec<u8> = Vec::with_capacity(256);
    let mut byte = [0u8; 1];
    loop {
        let read = reader.read(&mut byte)?;
        if read == 0 {
            return if buf.is_empty() {
                Ok(LineResult::Eof)
            } else {
                Ok(LineResult::Line(buf))
            };
        }
        if byte[0] == b'\n' {
            if buf.last() == Some(&b'\r') {
                buf.pop();
            }
            return Ok(LineResult::Line(buf));
        }
        if buf.len() >= MAX_LINE_BYTES {
            // Reject the overlong line, then drain it so the next request
            // starts at a fresh line boundary.
            loop {
                let read = reader.read(&mut byte)?;
                if read == 0 || byte[0] == b'\n' {
                    break;
                }
            }
            return Ok(LineResult::TooLong);
        }
        buf.push(byte[0]);
    }
}

/// Commands with exact arity.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Command {
    Open,
    Play,
    Pause,
    Resume,
    Position,
    Seek,
    StartAnalysis,
    StopAnalysis,
    Apply,
    Appearance,
    Stop,
    State,
    Ack,
}

impl Command {
    /// Parse a command name. Case-sensitive, no aliases.
    pub fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "open" => Command::Open,
            "play" => Command::Play,
            "pause" => Command::Pause,
            "resume" => Command::Resume,
            "position" => Command::Position,
            "seek" => Command::Seek,
            "start_analysis" => Command::StartAnalysis,
            "stop_analysis" => Command::StopAnalysis,
            "apply" => Command::Apply,
            "appearance" => Command::Appearance,
            "stop" => Command::Stop,
            "state" => Command::State,
            "ack" => Command::Ack,
            _ => return None,
        })
    }

    /// Exact number of tab-separated arguments after the command name.
    pub fn arity(self) -> usize {
        match self {
            Command::Open | Command::Position | Command::Seek | Command::Apply => 1,
            Command::Ack => 6,
            Command::Play
            | Command::Pause
            | Command::Resume
            | Command::StartAnalysis
            | Command::StopAnalysis
            | Command::Appearance
            | Command::Stop
            | Command::State => 0,
        }
    }
}

/// Strict decimal `u64`: ASCII digits only, no sign, no whitespace, no
/// overflow. Rejects `+5`, `-1`, ` 5`, `0x10` and wraparound.
pub fn parse_u64(text: &str) -> Option<u64> {
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    text.parse::<u64>().ok()
}

/// Strict decimal `u32` for request ids.
pub fn parse_u32(text: &str) -> Option<u32> {
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    text.parse::<u32>().ok()
}

/// Strict decimal `i64`, digits only (a leading `-` is rejected; use for
/// values that must be non-negative).
fn parse_nonneg_i64(text: &str) -> Option<i64> {
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    text.parse::<i64>().ok()
}

/// Adapter actions requested by the core, mapped for JSON.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Actions {
    pub pause: bool,
    pub resume: bool,
    pub cancel_analysis: bool,
    pub clear_cues: bool,
}

impl From<&Outcome> for Actions {
    fn from(outcome: &Outcome) -> Self {
        Actions {
            pause: outcome.pause_requested,
            resume: outcome.resume_requested,
            // The core reports obsolete analysis; the adapter cancels work.
            cancel_analysis: outcome.analysis_invalidated,
            clear_cues: outcome.cues_invalidated,
        }
    }
}

/// The protocol engine wrapping one controller.
#[derive(Debug)]
pub struct Bridge {
    core: HoldController,
}

impl Default for Bridge {
    fn default() -> Self {
        Bridge {
            core: HoldController::new(),
        }
    }
}

impl Bridge {
    /// Fresh bridge with a fresh controller.
    pub fn new() -> Self {
        Self::default()
    }

    /// The wrapped controller (read-only use by hosts needing snapshots).
    pub fn controller(&self) -> &HoldController {
        &self.core
    }

    /// Handle one already-decoded request line and return the JSON response.
    pub fn handle_line(&mut self, line: &[u8]) -> String {
        let Ok(text) = core::str::from_utf8(line) else {
            return self.error_json(None, codes::INVALID_UTF8);
        };
        let mut fields = text.split('\t');
        let Some(rid_token) = fields.next() else {
            return self.error_json(None, codes::BAD_REQUEST);
        };
        let request_id = parse_u32(rid_token);
        if request_id.is_none() {
            // The grammar requires a decimal u32 correlation id; a request
            // without one is malformed and must not be executed.
            return self.error_json(None, codes::BAD_REQUEST);
        }
        let Some(command_token) = fields.next() else {
            return self.error_json(request_id, codes::BAD_REQUEST);
        };
        // Bounded by the line cap; never an unbounded allocation.
        let args: Vec<&str> = fields.collect();
        let Some(command) = Command::parse(command_token) else {
            return self.error_json(request_id, codes::UNKNOWN_COMMAND);
        };
        if args.len() != command.arity() {
            return self.error_json(request_id, codes::BAD_REQUEST);
        }
        self.execute(command, request_id, &args)
    }

    /// Build an error response snapshot without changing state.
    pub fn error_json(&self, request_id: Option<u32>, code: &str) -> String {
        self.snapshot(request_id, Some(code), Actions::default())
    }

    fn execute(&mut self, command: Command, request_id: Option<u32>, args: &[&str]) -> String {
        match command {
            Command::Open => {
                let Some(handle) = parse_u64(args[0]) else {
                    return self.error_json(request_id, codes::BAD_REQUEST);
                };
                let outcome = self
                    .core
                    .apply(Intent::OpenMedia(MediaId::from_opaque(handle)));
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Play => {
                let outcome = self.core.apply(Intent::StartPlayback);
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Pause => {
                let outcome = self.core.apply(Intent::UserPause);
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Resume => {
                let outcome = self.core.apply(Intent::UserResume);
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Position => {
                let Some(ms) = self.position_arg(args[0]) else {
                    return self.error_json(request_id, codes::INVALID_POSITION);
                };
                let outcome = self.core.apply(Intent::PositionUpdate(ms));
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Seek => {
                let Some(ms) = self.position_arg(args[0]) else {
                    return self.error_json(request_id, codes::INVALID_POSITION);
                };
                let outcome = self.core.apply(Intent::Seek(ms));
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::StartAnalysis => {
                let outcome = self.core.apply(Intent::StartAnalysis);
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::StopAnalysis => {
                let outcome = self.core.apply(Intent::StopAnalysis);
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Apply => {
                let Some(revision) = parse_u64(args[0]) else {
                    return self.error_json(request_id, codes::BAD_REQUEST);
                };
                let outcome = self
                    .core
                    .apply(Intent::ApplyProcessingRevision(ProcessingRevision(
                        revision,
                    )));
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Appearance => {
                let outcome = self.core.apply(Intent::ApplyAppearance);
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::Stop => {
                let outcome = self.core.apply(Intent::StopMedia);
                self.snapshot_actions(request_id, Actions::from(&outcome))
            }
            Command::State => self.snapshot_actions(request_id, Actions::default()),
            Command::Ack => self.execute_ack(request_id, args),
        }
    }

    fn position_arg(&self, text: &str) -> Option<MediaMs> {
        parse_nonneg_i64(text).and_then(MediaMs::new)
    }

    /// ACK prevalidation, then application.
    ///
    /// The controller's `apply` reports only the resulting snapshot, not why
    /// an acknowledgement was refused, so the bridge mirrors the core's
    /// validation ladder against its public state first and never claims
    /// acceptance for an acknowledgement the core would ignore:
    /// pending hold -> session identity (media/epoch/revision/generation) ->
    /// interval validity -> coverage of the controller's own playhead.
    fn execute_ack(&mut self, request_id: Option<u32>, args: &[&str]) -> String {
        let Some(media) = parse_u64(args[0]) else {
            return self.error_json(request_id, codes::BAD_REQUEST);
        };
        let Some(epoch) = parse_u64(args[1]) else {
            return self.error_json(request_id, codes::BAD_REQUEST);
        };
        let Some(revision) = parse_u64(args[2]) else {
            return self.error_json(request_id, codes::BAD_REQUEST);
        };
        let Some(generation) = parse_u64(args[3]) else {
            return self.error_json(request_id, codes::BAD_REQUEST);
        };
        let Some(start) = self.position_arg(args[4]) else {
            return self.error_json(request_id, codes::BAD_REQUEST);
        };
        let Some(end) = self.position_arg(args[5]) else {
            return self.error_json(request_id, codes::BAD_REQUEST);
        };
        let ack = AckCoverage {
            media: MediaId::from_opaque(media),
            epoch: PositionEpoch(epoch),
            revision: ProcessingRevision(revision),
            generation: AnalysisGeneration(generation),
            start,
            end,
        };
        if let Some(code) = self.ack_rejection(&ack) {
            return self.error_json(request_id, code);
        }
        let was_satisfied = self.core.session_satisfied();
        let outcome = self.core.apply(Intent::AckCoverage(ack));
        // Safety net: if the core still refused an acknowledgement that
        // passed prevalidation, report honestly instead of claiming success.
        if !was_satisfied && !self.core.session_satisfied() {
            return self.error_json(request_id, codes::STALE_ACK);
        }
        self.snapshot_actions(request_id, Actions::from(&outcome))
    }

    /// Mirror of the core's refusal reasons, computed from public state.
    fn ack_rejection(&self, ack: &AckCoverage) -> Option<&'static str> {
        if !self.core.analysis_armed() || self.core.session_satisfied() {
            return Some(codes::NOT_PENDING);
        }
        let Some(current_media) = self.core.media() else {
            return Some(codes::NOT_PENDING);
        };
        if ack.media != current_media
            || ack.epoch != self.core.epoch()
            || ack.revision != self.core.revision()
            || ack.generation != self.core.generation()
        {
            return Some(codes::STALE_ACK);
        }
        if ack.end < ack.start {
            return Some(codes::INVALID_INTERVAL);
        }
        if !self.core.playhead().covered_by(ack.start, ack.end) {
            return Some(codes::NOT_COVERING);
        }
        None
    }

    /// Fixed-order JSON response with `ok: true`.
    fn snapshot_actions(&self, request_id: Option<u32>, actions: Actions) -> String {
        self.snapshot(request_id, None, actions)
    }

    fn snapshot(&self, request_id: Option<u32>, error: Option<&str>, actions: Actions) -> String {
        let mut out = String::with_capacity(320);
        out.push_str("{\"ok\":");
        out.push_str(if error.is_none() { "true" } else { "false" });
        out.push_str(",\"request_id\":");
        match request_id {
            Some(id) => push_json_string(&mut out, &id.to_string()),
            None => out.push_str("null"),
        }
        out.push_str(",\"error\":");
        match error {
            Some(code) => push_json_string(&mut out, code),
            None => out.push_str("null"),
        }
        out.push_str(",\"state\":");
        push_json_string(&mut out, state_token(self.core.state()));
        out.push_str(",\"media\":");
        match self.core.media() {
            Some(media) => push_json_string(&mut out, &media.get().to_string()),
            None => out.push_str("null"),
        }
        out.push_str(",\"epoch\":");
        push_json_string(&mut out, &self.core.epoch().get().to_string());
        out.push_str(",\"revision\":");
        push_json_string(&mut out, &self.core.revision().get().to_string());
        out.push_str(",\"generation\":");
        push_json_string(&mut out, &self.core.generation().get().to_string());
        out.push_str(",\"playhead_ms\":");
        push_json_string(&mut out, &self.core.playhead().get().to_string());
        out.push_str(",\"exhausted\":");
        out.push_str(if self.core.counters_exhausted() {
            "true"
        } else {
            "false"
        });
        out.push_str(",\"actions\":{\"pause\":");
        out.push_str(bool_token(actions.pause));
        out.push_str(",\"resume\":");
        out.push_str(bool_token(actions.resume));
        out.push_str(",\"cancel_analysis\":");
        out.push_str(bool_token(actions.cancel_analysis));
        out.push_str(",\"clear_cues\":");
        out.push_str(bool_token(actions.clear_cues));
        out.push_str("}}");
        out
    }
}

fn bool_token(value: bool) -> &'static str {
    if value {
        "true"
    } else {
        "false"
    }
}

fn state_token(state: PlaybackState) -> &'static str {
    match state {
        PlaybackState::Idle => "idle",
        PlaybackState::Playing => "playing",
        PlaybackState::UserPaused => "user_paused",
        PlaybackState::AnalysisHeld => "analysis_held",
    }
}

/// Append a JSON string with manual escaping.
///
/// Only fixed tokens and validated decimal digits are ever pushed, so the
/// escaping branches are a defense-in-depth no-op in practice.
fn push_json_string(out: &mut String, text: &str) {
    out.push('"');
    for character in text.chars() {
        match character {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            control if (control as u32) < 0x20 => {
                use std::fmt::Write as _;
                let _ = write!(out, "\\u{:04x}", control as u32);
            }
            other => out.push(other),
        }
    }
    out.push('"');
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line(text: &str) -> Vec<u8> {
        text.as_bytes().to_vec()
    }

    #[test]
    fn strict_number_parsing() {
        assert_eq!(parse_u64("18446744073709551615"), Some(u64::MAX));
        assert_eq!(parse_u64("18446744073709551616"), None); // overflow
        assert_eq!(parse_u64("+5"), None);
        assert_eq!(parse_u64("-1"), None);
        assert_eq!(parse_u64(" 5"), None);
        assert_eq!(parse_u64("0x10"), None);
        assert_eq!(parse_u64(""), None);
        assert_eq!(parse_u32("4294967295"), Some(u32::MAX));
        assert_eq!(parse_u32("4294967296"), None);
        // Non-negative media positions: the minus sign is not a digit.
        assert_eq!(parse_nonneg_i64("-1"), None);
        assert_eq!(parse_nonneg_i64("9223372036854775808"), None);
        assert_eq!(parse_nonneg_i64("9223372036854775807"), Some(i64::MAX));
    }

    #[test]
    fn bounded_line_reader_caps_and_drains() {
        // A line of exactly the cap is delivered; one byte more is rejected
        // and drained, and the next request starts at a fresh boundary.
        let input = format!("{}\n{}", "a".repeat(MAX_LINE_BYTES), "b");
        let mut reader = io::BufReader::new(input.as_bytes());
        match read_bounded_line(&mut reader).expect("read") {
            LineResult::Line(bytes) => assert_eq!(bytes.len(), MAX_LINE_BYTES),
            other => panic!("expected line, got {:?}", std::mem::discriminant(&other)),
        }
        let long = format!("{}\nnext\n", "c".repeat(MAX_LINE_BYTES + 1));
        let mut reader = io::BufReader::new(long.as_bytes());
        assert!(matches!(
            read_bounded_line(&mut reader).expect("read"),
            LineResult::TooLong
        ));
        match read_bounded_line(&mut reader).expect("read") {
            LineResult::Line(bytes) => assert_eq!(bytes, b"next"),
            _ => panic!("drain must not swallow the next line"),
        }
        let mut reader = io::BufReader::new("".as_bytes());
        assert!(matches!(
            read_bounded_line(&mut reader).expect("read"),
            LineResult::Eof
        ));
    }

    #[test]
    fn protocol_round_trip_preserves_u64_precision() {
        let mut bridge = Bridge::new();
        let response = bridge.handle_line(&line("4294967295\topen\t18446744073709551615"));
        assert!(response.contains("\"ok\":true"));
        assert!(response.contains("\"request_id\":\"4294967295\""));
        assert!(response.contains("\"media\":\"18446744073709551615\""));
        assert!(response.contains("\"state\":\"idle\""));
    }

    #[test]
    fn malformed_requests_are_rejected_without_panicking() {
        let mut bridge = Bridge::new();
        for text in [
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
        ] {
            let response = bridge.handle_line(&line(text));
            assert!(
                response.contains("\"ok\":false"),
                "must reject {text:?}: {response}"
            );
        }
    }

    #[test]
    fn invalid_utf8_is_rejected() {
        let mut bridge = Bridge::new();
        let response = bridge.handle_line(&[0xFF, 0xFE, b'\n']);
        assert!(response.contains("\"error\":\"invalid_utf8\""));
        assert!(response.contains("\"ok\":false"));
    }

    #[test]
    fn ack_ladder_codes_are_explicit() {
        // Generation arithmetic: open -> epoch 1 / generation 1, start_analysis -> 2,
        // stop -> 3, start_analysis again -> 4 (monotonic, never reset).
        let mut bridge = Bridge::new();
        bridge.handle_line(&line("1\topen\t7"));
        bridge.handle_line(&line("2\tplay"));
        bridge.handle_line(&line("3\tstart_analysis"));
        assert_eq!(bridge.controller().epoch().get(), 1);
        assert_eq!(bridge.controller().generation().get(), 2);
        // Nothing pending after a stop.
        bridge.handle_line(&line("4\tstop_analysis"));
        let response = bridge.handle_line(&line("5\tack\t7\t1\t0\t2\t0\t100"));
        assert!(response.contains("\"error\":\"not_pending\""), "{response}");
        // Re-arm, then a stale generation (previous session).
        bridge.handle_line(&line("6\tstart_analysis"));
        assert_eq!(bridge.controller().generation().get(), 4);
        let response = bridge.handle_line(&line("7\tack\t7\t1\t0\t2\t0\t100"));
        assert!(response.contains("\"error\":\"stale_ack\""), "{response}");
        // Current identity but no covering position.
        let response = bridge.handle_line(&line("8\tack\t7\t1\t0\t4\t500\t600"));
        assert!(
            response.contains("\"error\":\"not_covering\""),
            "{response}"
        );
        // Current identity, covering position -> accepted.
        bridge.handle_line(&line("9\tposition\t550"));
        let response = bridge.handle_line(&line("10\tack\t7\t1\t0\t4\t500\t600"));
        assert!(response.contains("\"ok\":true"), "{response}");
        assert!(response.contains("\"resume\":true"), "{response}");
        // Invalid interval.
        bridge.handle_line(&line("11\tstart_analysis"));
        let response = bridge.handle_line(&line("12\tack\t7\t1\t0\t5\t600\t500"));
        assert!(
            response.contains("\"error\":\"invalid_interval\""),
            "{response}"
        );
        // The interval for the current position then releases.
        let response = bridge.handle_line(&line("13\tack\t7\t1\t0\t5\t500\t600"));
        assert!(response.contains("\"ok\":true"), "{response}");
    }
}
