// SPDX-License-Identifier: GPL-2.0-or-later
//! Sequential stdin/stdout bridge process.
//!
//! Reads one request line at a time with a hard byte bound, applies it to
//! the controller and writes exactly one JSON response line. No filesystem,
//! shell, network, threads or clocks are used. EOF exits cleanly. stderr
//! only ever carries fixed short status strings — never request data.

use std::io::{self, BufWriter, Write};

use tihulu_playback_bridge::{codes, read_bounded_line, Bridge, LineResult};

fn main() {
    let stdin = io::stdin();
    let mut reader = io::BufReader::new(stdin.lock());
    let stdout = io::stdout();
    let mut writer = BufWriter::new(stdout.lock());
    let mut bridge = Bridge::new();

    loop {
        match read_bounded_line(&mut reader) {
            Ok(LineResult::Line(bytes)) => {
                let response = bridge.handle_line(&bytes);
                if writeln!(writer, "{response}").is_err() {
                    eprintln!("bridge: stdout write failed");
                    return;
                }
            }
            Ok(LineResult::TooLong) => {
                let response = bridge.error_json(None, codes::LINE_TOO_LONG);
                if writeln!(writer, "{response}").is_err() {
                    eprintln!("bridge: stdout write failed");
                    return;
                }
            }
            Ok(LineResult::Eof) => {
                if writer.flush().is_err() {
                    eprintln!("bridge: stdout flush failed");
                    return;
                }
                return; // clean exit
            }
            Err(_) => {
                eprintln!("bridge: stdin read failed");
                let _ = writer.flush();
                std::process::exit(1);
            }
        }
        if writer.flush().is_err() {
            eprintln!("bridge: stdout flush failed");
            return;
        }
    }
}
