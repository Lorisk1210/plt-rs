//! Base64 (RFC 4648, standard alphabet with padding), as used to embed
//! images in HTML and SVG documents: encoding, and decoding.

/// The standard alphabet.
const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/// `data` in base64 on one line.
///
/// ```
/// assert_eq!(pltrs_codec::base64::encode(b"plt"), "cGx0");
/// assert_eq!(pltrs_codec::base64::encode(b"pl"), "cGw=");
/// ```
pub fn encode(data: &[u8]) -> String {
    let mut out = String::with_capacity(data.len().div_ceil(3) * 4);
    for chunk in data.chunks(3) {
        let bytes = [
            chunk[0],
            chunk.get(1).copied().unwrap_or(0),
            chunk.get(2).copied().unwrap_or(0),
        ];
        let n = u32::from(bytes[0]) << 16 | u32::from(bytes[1]) << 8 | u32::from(bytes[2]);
        let symbols =
            [18, 12, 6, 0].map(|shift| char::from(ALPHABET[((n >> shift) & 63) as usize]));
        let kept = chunk.len() + 1;
        out.extend(&symbols[..kept]);
        out.extend(std::iter::repeat_n('=', 4 - kept));
    }
    out
}

/// `data` in base64 in lines of 76 characters, each ending with a newline
/// (Python's `base64.encodebytes`, MIME style).
///
/// ```
/// let text = pltrs_codec::base64::encode_lines(&[0; 60]);
/// assert_eq!(text.lines().map(str::len).collect::<Vec<_>>(), [76, 4]);
/// assert!(text.ends_with('\n'));
/// ```
pub fn encode_lines(data: &[u8]) -> String {
    // 57 bytes make 76 characters.
    data.chunks(57).map(|chunk| encode(chunk) + "\n").collect()
}

/// Why text is not valid base64.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Base64Error {
    /// A character outside the alphabet, padding and line breaks, at this
    /// byte offset.
    InvalidCharacter(usize),
    /// The characters do not form whole groups of four, or padding is
    /// misplaced.
    InvalidLength,
}

impl std::fmt::Display for Base64Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::InvalidCharacter(at) => write!(f, "invalid base64 character at offset {at}"),
            Self::InvalidLength => f.write_str("base64 text is not a whole number of groups"),
        }
    }
}

impl std::error::Error for Base64Error {}

// Alphabet values fit in six bits. All other entries set a higher bit.
const PAD: u8 = 64;
const LINE_BREAK: u8 = 65;
const INVALID: u8 = 255;

const VALUES: [u8; 256] = {
    let mut table = [INVALID; 256];
    let mut i = 0;
    while i < ALPHABET.len() {
        table[ALPHABET[i] as usize] = i as u8;
        i += 1;
    }
    table[b'=' as usize] = PAD;
    table[b'\r' as usize] = LINE_BREAK;
    table[b'\n' as usize] = LINE_BREAK;
    table
};

fn unpack(a: u8, b: u8, c: u8, d: u8) -> [u8; 3] {
    [a << 2 | b >> 4, b << 4 | c >> 2, c << 6 | d]
}

fn check_characters(input: &[u8], offset: usize) -> Result<(), Base64Error> {
    for (i, &byte) in input.iter().enumerate() {
        if VALUES[usize::from(byte)] == INVALID {
            return Err(Base64Error::InvalidCharacter(offset + i));
        }
    }
    Ok(())
}

/// The bytes of base64 `text` (standard alphabet, with padding). Line
/// breaks (`\n`, `\r`) are skipped, as in [`encode_lines`]'s output.
///
/// ```
/// assert_eq!(pltrs_codec::base64::decode("cGx0"), Ok(b"plt".to_vec()));
/// assert_eq!(pltrs_codec::base64::decode("cG\nw="), Ok(b"pl".to_vec()));
/// assert!(pltrs_codec::base64::decode("cGw").is_err());
/// ```
///
/// # Errors
///
/// When `text` holds other characters, or is not made of whole groups of
/// four characters with padding only at the end.
pub fn decode(text: &str) -> Result<Vec<u8>, Base64Error> {
    let mut input = text.as_bytes();
    // Check the first four bytes before we allocate the output.
    check_characters(&input[..input.len().min(4)], 0)?;
    let mut out = Vec::with_capacity(input.len() / 4 * 3);
    while !input.is_empty() {
        if let Some((group, rest)) = input.split_first_chunk::<4>() {
            let [a, b, c, d] = group.map(|byte| VALUES[usize::from(byte)]);
            if a | b | c | d < PAD {
                out.extend_from_slice(&unpack(a, b, c, d));
                input = rest;
                continue;
            }
        }

        // Line breaks can split a group anywhere, even between padding characters.
        let mut bytes = input.iter();
        let mut symbols = bytes
            .by_ref()
            .map(|&b| VALUES[usize::from(b)])
            .filter(|&v| v != LINE_BREAK);
        let Some(a) = symbols.next() else { break };
        let [b, c, d] = std::array::from_fn(|_| symbols.next().unwrap_or(INVALID));
        let len = match [a, b, c, d] {
            [0..PAD, 0..PAD, 0..PAD, 0..PAD] => 3,
            [0..PAD, 0..PAD, 0..PAD, PAD] if symbols.next().is_none() => 2,
            [0..PAD, 0..PAD, PAD, PAD] if symbols.next().is_none() => 1,
            _ => {
                // An invalid character takes precedence even if it follows bad padding.
                check_characters(input, text.len() - input.len())?;
                return Err(Base64Error::InvalidLength);
            }
        };
        out.extend_from_slice(&unpack(a, b, c, d)[..len]);
        input = bytes.as_slice();
    }
    // Padding leaves at most two spare bytes. Release the space that
    // line breaks took in the input, which can be most of the text.
    if out.capacity() - out.len() > 2 {
        out.shrink_to_fit();
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rfc_4648_vectors() {
        let cases = [
            ("", ""),
            ("f", "Zg=="),
            ("fo", "Zm8="),
            ("foo", "Zm9v"),
            ("foob", "Zm9vYg=="),
            ("fooba", "Zm9vYmE="),
            ("foobar", "Zm9vYmFy"),
        ];
        for (plain, coded) in cases {
            assert_eq!(encode(plain.as_bytes()), coded);
        }
        assert_eq!(encode(&[0xff, 0xfe]), "//4=");
        assert_eq!(encode_lines(b""), "");
        for (plain, coded) in cases {
            assert_eq!(decode(coded), Ok(plain.as_bytes().to_vec()));
        }
    }

    #[test]
    fn decoding_reverses_encoding() {
        let data: Vec<u8> = (0..=255)
            .chain((0..100_u32).map(|i| (i * 7 % 256) as u8))
            .collect();
        for len in 0..data.len() {
            assert_eq!(decode(&encode(&data[..len])).as_deref(), Ok(&data[..len]));
        }
        assert_eq!(decode(&encode_lines(&data)), Ok(data));
    }

    #[test]
    fn line_breaks_can_split_any_group() {
        assert_eq!(decode("\r\n\n\r"), Ok(vec![]));
        for (text, plain) in [("Zm9vYg==", "foob"), ("Zm9vYmE=", "fooba")] {
            for at in 0..=text.len() {
                for separator in ["\r", "\n", "\r\n"] {
                    let mut wrapped = text.to_owned();
                    wrapped.insert_str(at, separator);
                    assert_eq!(decode(&wrapped).as_deref(), Ok(plain.as_bytes()));
                }
            }
        }
        assert_eq!(decode("\r/\nA\r=\n=\r"), Ok(vec![0xfc]));
    }

    #[test]
    fn padding_discards_unused_bits() {
        assert_eq!(decode("Z/=="), Ok(b"g".to_vec()));
        assert_eq!(decode("Zm/="), Ok(b"fo".to_vec()));
    }

    #[test]
    fn invalid_characters_take_precedence_over_length_and_padding() {
        for (text, at) in [
            ("é", 0),
            ("\r\nA\t", 3),
            ("Zm9v\n=abc\r\né!", 11),
            ("Zg==\r\nAA !", 8),
            ("Zm9vYg=\n=𝛼", 9),
        ] {
            assert_eq!(decode(text), Err(Base64Error::InvalidCharacter(at)));
        }
    }

    #[test]
    fn bad_text_is_rejected() {
        assert_eq!(decode("ab$d"), Err(Base64Error::InvalidCharacter(2)));
        for text in [
            "a",
            "ab",
            "abc",
            "====",
            "a===",
            "=abc",
            "a=bc",
            "ab=c",
            "ab==cdef",
            "abc=\r\nZg==",
            "Zm9vYg=\n",
        ] {
            assert_eq!(decode(text), Err(Base64Error::InvalidLength), "{text:?}");
        }
    }
}
