// A JSON reader and writer that answer as CPython's json module does, so a digest recomputed here is the one the
// reference verifier computes. encoding/json is not used: it replaces a lone surrogate and invalid UTF-8 with
// U+FFFD, matches members without regard to case, and keeps the last of a repeated member.

package receiptverify

import (
	"errors"
	"fmt"
	"math"
	"slices"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	// maxIntDigits is CPython's default limit on the digits of one integer.
	maxIntDigits = 4300
	// maxDepth is the nesting CPython 3.13 reads on the reference platform; its own limit varies by build.
	maxDepth = 9998
)

// A decoded value is nil, bool, integer, float64, string, []any or map[string]any. A string holds UTF-8, except
// that a lone surrogate keeps its three-byte form, so byte order is code point order.
type integer string // the decimal digits, with -0 read as 0

var errNonFinite = errors.New("non-finite JSON number")

type parser struct {
	data  []byte
	at    int
	depth int
}

func parseJSON(data []byte) (any, error) {
	if !utf8.Valid(data) {
		return nil, errors.New("invalid UTF-8")
	}
	p := &parser{data: data}
	p.space()
	value, err := p.value()
	if err != nil {
		return nil, err
	}
	p.space()
	if p.at != len(p.data) {
		return nil, p.fail("extra data")
	}
	return value, nil
}

func (p *parser) fail(what string) error { return fmt.Errorf("%s at byte %d", what, p.at) }

func (p *parser) peek() byte {
	if p.at < len(p.data) {
		return p.data[p.at]
	}
	return 0
}

func (p *parser) space() {
	for p.at < len(p.data) {
		switch p.data[p.at] {
		case ' ', '\t', '\n', '\r':
			p.at++
		default:
			return
		}
	}
}

func (p *parser) word(w string) bool {
	if len(p.data)-p.at >= len(w) && string(p.data[p.at:p.at+len(w)]) == w {
		p.at += len(w)
		return true
	}
	return false
}

func (p *parser) value() (any, error) {
	switch c := p.peek(); {
	case c == '"':
		return p.str()
	case c == '{':
		return p.object()
	case c == '[':
		return p.array()
	case p.word("null"):
		return nil, nil
	case p.word("true"):
		return true, nil
	case p.word("false"):
		return false, nil
	case p.word("NaN"), p.word("Infinity"), p.word("-Infinity"):
		return nil, errNonFinite
	case c == '-' || (c >= '0' && c <= '9'):
		return p.number()
	}
	return nil, p.fail("expecting a value")
}

func (p *parser) enter() error {
	p.at++
	p.depth++
	if p.depth > maxDepth {
		return p.fail("nesting is too deep")
	}
	p.space()
	return nil
}

func (p *parser) leave(value any) (any, error) {
	p.at++
	p.depth--
	return value, nil
}

func (p *parser) object() (any, error) {
	if err := p.enter(); err != nil {
		return nil, err
	}
	out := map[string]any{}
	if p.peek() == '}' {
		return p.leave(out)
	}
	for {
		if p.peek() != '"' {
			return nil, p.fail("expecting a member name")
		}
		key, err := p.str()
		if err != nil {
			return nil, err
		}
		p.space()
		if p.peek() != ':' {
			return nil, p.fail("expecting ':'")
		}
		p.at++
		p.space()
		value, err := p.value()
		if err != nil {
			return nil, err
		}
		if _, seen := out[key]; seen {
			return nil, p.fail("duplicate JSON key")
		}
		out[key] = value
		p.space()
		switch p.peek() {
		case '}':
			return p.leave(out)
		case ',':
			p.at++
			p.space()
		default:
			return nil, p.fail("expecting ',' or '}'")
		}
	}
}

func (p *parser) array() (any, error) {
	if err := p.enter(); err != nil {
		return nil, err
	}
	out := []any{}
	if p.peek() == ']' {
		return p.leave(out)
	}
	for {
		value, err := p.value()
		if err != nil {
			return nil, err
		}
		out = append(out, value)
		p.space()
		switch p.peek() {
		case ']':
			return p.leave(out)
		case ',':
			p.at++
			p.space()
		default:
			return nil, p.fail("expecting ',' or ']'")
		}
	}
}

func (p *parser) digits() int {
	start := p.at
	for c := p.peek(); c >= '0' && c <= '9'; c = p.peek() {
		p.at++
	}
	return p.at - start
}

func (p *parser) number() (any, error) {
	start := p.at
	if p.peek() == '-' {
		p.at++
	}
	whole := 1
	if p.peek() == '0' {
		p.at++
	} else if whole = p.digits(); whole == 0 {
		return nil, p.fail("expecting a value")
	}
	float := false
	// A '.' or 'e' with no digit after it ends the number, and then reads as extra data.
	if mark := p.at; p.peek() == '.' {
		p.at++
		if p.digits() == 0 {
			p.at = mark
		} else {
			float = true
		}
	}
	if mark := p.at; p.peek() == 'e' || p.peek() == 'E' {
		p.at++
		if p.peek() == '+' || p.peek() == '-' {
			p.at++
		}
		if p.digits() == 0 {
			p.at = mark
		} else {
			float = true
		}
	}
	token := string(p.data[start:p.at])
	if float {
		// An overflow gives an infinity, refused; an underflow gives zero, kept.
		value, _ := strconv.ParseFloat(token, 64)
		if math.IsInf(value, 0) {
			return nil, errNonFinite
		}
		return value, nil
	}
	if whole > maxIntDigits {
		return nil, p.fail("integer has too many digits")
	}
	if token == "-0" {
		token = "0"
	}
	return integer(token), nil
}

func (p *parser) hex4(at int) (rune, bool) {
	if at+4 > len(p.data) {
		return 0, false
	}
	// Four hex digits fit 16 bits, so the conversion to a rune never wraps.
	n, err := strconv.ParseUint(string(p.data[at:at+4]), 16, 16)
	return rune(n), err == nil
}

// appendCode writes a code point as UTF-8, and a surrogate in the same three-byte form instead of U+FFFD.
func appendCode(out []byte, r rune) []byte {
	if r >= 0xD800 && r <= 0xDFFF {
		return append(out, byte(0xE0|r>>12), byte(0x80|(r>>6)&0x3F), byte(0x80|r&0x3F))
	}
	return utf8.AppendRune(out, r)
}

// decodeCode is appendCode's inverse on the first code point of s.
func decodeCode(s string) (rune, int) {
	if len(s) >= 3 && s[0] == 0xED && s[1] >= 0xA0 && s[1] <= 0xBF {
		return 0xD000 | rune(s[1]&0x3F)<<6 | rune(s[2]&0x3F), 3
	}
	return utf8.DecodeRuneInString(s)
}

func (p *parser) str() (string, error) {
	p.at++
	var out []byte
	for {
		if p.at >= len(p.data) {
			return "", p.fail("unterminated string")
		}
		c := p.data[p.at]
		switch {
		case c == '"':
			p.at++
			return string(out), nil
		case c < 0x20:
			return "", p.fail("control character in a string")
		case c != '\\':
			out = append(out, c)
			p.at++
			continue
		}
		if p.at+1 >= len(p.data) {
			return "", p.fail("unterminated string")
		}
		escape := p.data[p.at+1]
		p.at += 2
		if i := strings.IndexByte(`"\/bfnrt`, escape); i >= 0 {
			out = append(out, "\"\\/\b\f\n\r\t"[i])
			continue
		}
		r, ok := p.hex4(p.at)
		if escape != 'u' || !ok {
			return "", p.fail("invalid escape")
		}
		p.at += 4
		if r >= 0xD800 && r <= 0xDBFF && p.word(`\u`) {
			low, ok := p.hex4(p.at)
			switch {
			case !ok:
				return "", p.fail("invalid escape")
			case low >= 0xDC00 && low <= 0xDFFF:
				r = 0x10000 + (r-0xD800)<<10 + (low - 0xDC00)
				p.at += 4
			default:
				p.at -= 2 // not its pair: read again as its own escape
			}
		}
		out = appendCode(out, r)
	}
}

// canonical is json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True) over decoded values.
func canonical(value any) []byte { return appendValue(nil, value) }

func appendValue(out []byte, value any) []byte {
	switch v := value.(type) {
	case nil:
		return append(out, "null"...)
	case bool:
		return strconv.AppendBool(out, v)
	case integer:
		return append(out, v...)
	case int:
		return strconv.AppendInt(out, int64(v), 10)
	case float64:
		return appendFloat(out, v)
	case string:
		return appendString(out, v)
	case []any:
		out = append(out, '[')
		for i, item := range v {
			if i > 0 {
				out = append(out, ',')
			}
			out = appendValue(out, item)
		}
		return append(out, ']')
	case map[string]any:
		out = append(out, '{')
		for i, key := range sortedKeys(v) {
			if i > 0 {
				out = append(out, ',')
			}
			out = appendValue(append(appendString(out, key), ':'), v[key])
		}
		return append(out, '}')
	}
	panic(fmt.Sprintf("canonical: unsupported %T", value))
}

func sortedKeys[V any](m map[string]V) []string {
	keys := make([]string, 0, len(m))
	for key := range m {
		keys = append(keys, key)
	}
	slices.Sort(keys)
	return keys
}

// appendFloat is Python's repr: fixed notation for a decimal exponent from -4 to 15, else scientific.
func appendFloat(out []byte, f float64) []byte {
	sci := strconv.FormatFloat(f, 'e', -1, 64)
	exp, _ := strconv.Atoi(sci[strings.IndexByte(sci, 'e')+1:])
	if exp < -4 || exp >= 16 {
		return append(out, sci...)
	}
	fixed := strconv.FormatFloat(f, 'f', -1, 64)
	if !strings.Contains(fixed, ".") {
		fixed += ".0"
	}
	return append(out, fixed...)
}

func appendString(out []byte, s string) []byte {
	const hex = "0123456789abcdef"
	unit := func(r rune) {
		out = append(out, '\\', 'u', hex[r>>12&15], hex[r>>8&15], hex[r>>4&15], hex[r&15])
	}
	out = append(out, '"')
	for i := 0; i < len(s); {
		r, size := decodeCode(s[i:])
		i += size
		if at := strings.IndexRune("\"\\\b\f\n\r\t", r); at >= 0 {
			out = append(out, '\\', `"\bfnrt`[at])
		} else if r >= ' ' && r <= '~' {
			out = append(out, byte(r))
		} else if r > 0xFFFF {
			unit(0xD800 + (r-0x10000)>>10)
			unit(0xDC00 + (r-0x10000)&0x3FF)
		} else {
			unit(r)
		}
	}
	return append(out, '"')
}

// Canonical writes a value built by this package's callers the way every digest and --json line is written.
func Canonical(value any) []byte { return canonical(value) }
