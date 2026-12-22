package receiptverify

import (
	"errors"
	"strings"
	"testing"
)

// Every expected string is what CPython 3.13 writes for the same input.
func TestCanonicalMatchesPython(t *testing.T) {
	cases := []struct{ in, want string }{
		{`{"b":1,"a":2,"Z":3,"":4}`, `{"":4,"Z":3,"a":2,"b":1}`},
		{`{"\ud800\udc00":1,"\ue000":2,"\ud800":3}`, `{"\ud800":3,"\ue000":2,"\ud800\udc00":1}`},
		{`"\ud800\ud800\udc00\udfff"`, `"\ud800\ud800\udc00\udfff"`},
		{`"a\/b<>&\u2028\u007f\u0000\b\f\n\r\t\"\\é"`, `"a/b<>&\u2028\u007f\u0000\b\f\n\r\t\"\\\u00e9"`},
		{"\"\U0001f600\"", `"\ud83d\ude00"`},
		{`[-0,-0.0,1,1.0,1e0,1E+2]`, `[0,-0.0,1,1.0,1.0,100.0]`},
		{`[1e15,1e16,1e22,1e-4,1e-5,0.1,-1.5e-7]`, `[1000000000000000.0,1e+16,1e+22,0.0001,1e-05,0.1,-1.5e-07]`},
		{`[1.7976931348623157e308,5e-324,1e-999,-1e-999]`, `[1.7976931348623157e+308,5e-324,0.0,-0.0]`},
		{`123456789012345678901234567890`, `123456789012345678901234567890`},
		{" \t\r\n{ \"a\" : [ true , false , null ] } \n", `{"a":[true,false,null]}`},
	}
	for _, c := range cases {
		value, err := parseJSON([]byte(c.in))
		if err != nil {
			t.Errorf("%q: %v", c.in, err)
		} else if got := string(canonical(value)); got != c.want {
			t.Errorf("%q: got %s, want %s", c.in, got, c.want)
		}
	}
}

func TestParserRefuses(t *testing.T) {
	for _, in := range []string{
		``, ` `, `{`, `[1,]`, `{"a":1,}`, `{a:1}`, `{"a":1,"a":1}`, `[{"a":1,"\u0061":2}]`, `1 2`, `{}x`, `01`, `1.`,
		`.5`, `+1`, `1e`, `-`, `tru`, "\"a\nb\"", `"\x41"`, `"\u12"`, `"abc`, "\"\xff\"", "\"\xed\xa0\x80\"",
		"\xef\xbb\xbf{}", "\x0c{}", strings.Repeat("1", maxIntDigits+1),
		strings.Repeat("[", maxDepth+1) + strings.Repeat("]", maxDepth+1),
	} {
		if value, err := parseJSON([]byte(in)); err == nil {
			t.Errorf("%.40q was read as %.40s", in, canonical(value))
		}
	}
	for _, in := range []string{`NaN`, `Infinity`, `-Infinity`, `1e999`, `[-1e999]`} {
		if _, err := parseJSON([]byte(in)); !errors.Is(err, errNonFinite) {
			t.Errorf("%q: got %v, want non-finite", in, err)
		}
	}
	for _, in := range []string{
		"-" + strings.Repeat("1", maxIntDigits),
		strings.Repeat("[", maxDepth) + strings.Repeat("]", maxDepth),
	} {
		if _, err := parseJSON([]byte(in)); err != nil {
			t.Errorf("%.20q: %v", in, err)
		}
	}
}
