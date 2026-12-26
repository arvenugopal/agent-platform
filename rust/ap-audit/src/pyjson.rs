//! JSON output that matches Python's `json.dumps(obj, sort_keys=True, separators=(",", ":"))`.
//!
//! The audit hash covers the serialized payload, so the Rust side has to produce the exact
//! bytes Python produces: keys sorted by code point, no spaces, non-ASCII escaped as `\uXXXX`
//! (`ensure_ascii=True`), and floats printed the way Python's `repr(float)` prints them.

use serde_json::Value;

/// Serialize `value` exactly as Python's compact, key-sorted `json.dumps` does.
pub fn dumps_sorted(value: &Value) -> String {
    let mut out = String::with_capacity(64);
    write_value(&mut out, value);
    out
}

fn write_value(out: &mut String, value: &Value) {
    match value {
        Value::Null => out.push_str("null"),
        Value::Bool(true) => out.push_str("true"),
        Value::Bool(false) => out.push_str("false"),
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                out.push_str(&i.to_string());
            } else if let Some(u) = n.as_u64() {
                out.push_str(&u.to_string());
            } else if let Some(f) = n.as_f64() {
                out.push_str(&float_repr(f));
            }
        }
        Value::String(s) => write_str(out, s),
        Value::Array(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_value(out, item);
            }
            out.push(']');
        }
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            // Rust compares strings by UTF-8 bytes, which orders them by code point,
            // the same order Python uses for `sort_keys=True`.
            keys.sort();
            out.push('{');
            for (i, key) in keys.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_str(out, key);
                out.push(':');
                write_value(out, &map[key.as_str()]);
            }
            out.push('}');
        }
    }
}

/// Python's `ensure_ascii` string encoder: everything outside `' '..='~'` is escaped.
pub fn write_str(out: &mut String, s: &str) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            ' '..='~' => out.push(ch),
            _ => {
                let mut buf = [0u16; 2];
                for unit in ch.encode_utf16(&mut buf) {
                    out.push_str(&format!("\\u{:04x}", unit));
                }
            }
        }
    }
    out.push('"');
}

/// Python `repr(float)`: shortest round-trip digits, positional for exponents in
/// `-4..16`, otherwise scientific with a signed, at least two-digit exponent.
pub fn float_repr(f: f64) -> String {
    if f.is_nan() {
        return "NaN".to_string();
    }
    if f.is_infinite() {
        return if f > 0.0 {
            "Infinity".to_string()
        } else {
            "-Infinity".to_string()
        };
    }
    // `{:e}` gives the shortest digit count that round-trips. When two strings of that
    // length both round-trip, Rust and Python can pick different ones, so re-format at that
    // length with `{:.Ne}`, which rounds the exact value half-to-even like Python's repr.
    let shortest = format!("{:e}", f);
    let shortest_len = shortest
        .split_once('e')
        .map(|(m, _)| m.chars().filter(char::is_ascii_digit).count())
        .unwrap_or(1);
    let rounded = format!("{:.*e}", shortest_len.saturating_sub(1), f);
    // Next to a power of two the round-trip interval is lopsided, and the nearest string
    // of that length can fall outside it. Python then keeps the shortest string that
    // does round-trip, which is what `{:e}` already gave us.
    let sci = if rounded
        .parse::<f64>()
        .map(|v| v.to_bits() == f.to_bits())
        .unwrap_or(false)
    {
        rounded
    } else {
        shortest
    };
    let (mantissa, exp) = sci
        .split_once('e')
        .expect("LowerExp always has an exponent");
    let exp: i32 = exp.parse().expect("exponent is an integer");
    let (negative, mantissa) = match mantissa.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, mantissa),
    };
    let mut digits: String = mantissa.chars().filter(|c| *c != '.').collect();
    while digits.len() > 1 && digits.ends_with('0') {
        digits.pop();
    }
    let mut out = String::new();
    if negative {
        out.push('-');
    }
    if (-4..16).contains(&exp) {
        if exp >= 0 {
            let int_len = (exp + 1) as usize;
            if digits.len() <= int_len {
                out.push_str(&digits);
                out.push_str(&"0".repeat(int_len - digits.len()));
                out.push_str(".0");
            } else {
                out.push_str(&digits[..int_len]);
                out.push('.');
                out.push_str(&digits[int_len..]);
            }
        } else {
            out.push_str("0.");
            out.push_str(&"0".repeat((-exp - 1) as usize));
            out.push_str(&digits);
        }
    } else {
        out.push_str(&digits[..1]);
        if digits.len() > 1 {
            out.push('.');
            out.push_str(&digits[1..]);
        }
        out.push('e');
        out.push(if exp < 0 { '-' } else { '+' });
        out.push_str(&format!("{:02}", exp.abs()));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn floats_match_python_repr() {
        let cases = [
            (0.0, "0.0"),
            (-0.0, "-0.0"),
            (1.0, "1.0"),
            (0.1, "0.1"),
            (0.1 + 0.2, "0.30000000000000004"),
            (1e16, "1e+16"),
            (1.5e-7, "1.5e-07"),
            (123456.789, "123456.789"),
            (0.0001, "0.0001"),
            (0.00001, "1e-05"),
            (1e100, "1e+100"),
            (9999999999999998.0, "9999999999999998.0"),
            (2.5, "2.5"),
            (-3.25e-10, "-3.25e-10"),
            (562949953421312.2, "562949953421312.2"),
            (5.960464477539063e-08, "5.960464477539063e-08"),
        ];
        for (value, expected) in cases {
            assert_eq!(float_repr(value), expected, "value {value:?}");
        }
    }

    #[test]
    fn objects_are_sorted_and_compact() {
        let v = json!({"b": 1, "a": [true, null, "x"], "é": "ü", "nested": {"z": 0.5, "y": -2}});
        assert_eq!(
            dumps_sorted(&v),
            r#"{"a":[true,null,"x"],"b":1,"nested":{"y":-2,"z":0.5},"\u00e9":"\u00fc"}"#
        );
    }

    #[test]
    fn astral_characters_use_surrogate_pairs() {
        assert_eq!(dumps_sorted(&json!("🙂")), r#""\ud83d\ude42""#);
        assert_eq!(dumps_sorted(&json!("a\u{7f}b\u{1}")), r#""a\u007fb\u0001""#);
    }
}
