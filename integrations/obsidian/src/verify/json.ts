// A JSON reader and writer that answer as CPython's json module does, so a digest recomputed here is the one the
// reference verifier computes. JSON.parse is not used: it keeps the last of a repeated member, reads 1.0 as 1,
// and rounds a large integer.

/** An integer, kept as its decimal digits so that no size is rounded and 1 stays apart from 1.0. */
export class Integer {
  constructor(readonly digits: string) {}
}

export type JsonObject = Map<string, Json>;
export type Json = null | boolean | Integer | number | string | Json[] | JsonObject;

/** CPython's default limit on the digits of one integer. */
const MAX_INT_DIGITS = 4300;
/** The nesting CPython 3.13 reads on the reference platform; its own limit varies by build. */
const MAX_DEPTH = 9998;

const NUMBER = /(-?(?:0|[1-9][0-9]*))(\.[0-9]+)?([eE][+-]?[0-9]+)?/y;
const HEX4 = /[0-9a-fA-F]{4}/y;
const WORDS: [string, null | boolean][] = [["null", null], ["true", true], ["false", false]];
const ESCAPES: Record<string, string> = {
  '"': '"', "\\": "\\", "/": "/", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t",
};
const SHORT = new Map([
  ['"', '\\"'], ["\\", "\\\\"], ["\b", "\\b"], ["\f", "\\f"], ["\n", "\\n"], ["\r", "\\r"], ["\t", "\\t"],
]);

export function isObject(value: Json | undefined): value is JsonObject {
  return value instanceof Map;
}

/** The string a key holds, for keys whose shape has already been checked. */
export function textOf(object: JsonObject, key: string): string {
  const value = object.get(key);
  if (typeof value !== "string") throw new TypeError(`${key} is not a string`);
  return value;
}

export function parseJson(data: Uint8Array): Json {
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(data);
  } catch {
    throw new Error("invalid UTF-8");
  }
  return new Parser(text).parse();
}

type Frame = { list: Json[] } | { map: JsonObject; key: string };

class Parser {
  private at = 0;

  constructor(private readonly text: string) {}

  /** Containers are held on a list, not on the call stack, which a phone runs out of first. */
  parse(): Json {
    const open: Frame[] = [];
    this.space();
    for (;;) {
      let value: Json;
      const start = this.text[this.at];
      if (start === "[" || start === "{") {
        if (open.length >= MAX_DEPTH) throw this.fail("nesting is too deep");
        this.at++;
        this.space();
        if (start === "[") {
          value = [];
          if (this.text[this.at] !== "]") {
            open.push({ list: value });
            continue;
          }
        } else {
          value = new Map<string, Json>();
          if (this.text[this.at] !== "}") {
            open.push({ map: value, key: this.memberName(value) });
            continue;
          }
        }
        this.at++;
      } else {
        value = this.scalar();
      }
      // A finished value goes into its container, which may finish that one too.
      for (;;) {
        this.space();
        const frame = open[open.length - 1];
        if (!frame) {
          if (this.at !== this.text.length) throw this.fail("extra data");
          return value;
        }
        const isList = "list" in frame;
        if (isList) frame.list.push(value);
        else frame.map.set(frame.key, value);
        const next = this.text[this.at];
        if (next === ",") {
          this.at++;
          this.space();
          if (!isList) frame.key = this.memberName(frame.map);
          break;
        }
        if (next !== (isList ? "]" : "}")) throw this.fail(`expecting ',' or '${isList ? "]" : "}"}'`);
        this.at++;
        open.pop();
        value = isList ? frame.list : frame.map;
      }
    }
  }

  private fail(what: string): Error {
    return new Error(`${what} at character ${this.at}`);
  }

  private space(): void {
    while (this.at < this.text.length && " \t\n\r".includes(this.text.charAt(this.at))) this.at++;
  }

  private memberName(map: JsonObject): string {
    if (this.text[this.at] !== '"') throw this.fail("expecting a member name");
    const key = this.string();
    if (map.has(key)) throw this.fail("duplicate JSON key");
    this.space();
    if (this.text[this.at] !== ":") throw this.fail("expecting ':'");
    this.at++;
    this.space();
    return key;
  }

  private scalar(): Json {
    if (this.text[this.at] === '"') return this.string();
    for (const [word, value] of WORDS) {
      if (this.text.startsWith(word, this.at)) {
        this.at += word.length;
        return value;
      }
    }
    for (const word of ["NaN", "Infinity", "-Infinity"]) {
      if (this.text.startsWith(word, this.at)) throw new Error("non-finite JSON number");
    }
    NUMBER.lastIndex = this.at;
    const [token, whole = "", fraction, exponent] = NUMBER.exec(this.text) ?? [];
    if (token === undefined) throw this.fail("expecting a value");
    if (fraction !== undefined || exponent !== undefined) {
      const value = Number(token);
      if (!Number.isFinite(value)) throw new Error("non-finite JSON number");
      this.at += token.length;
      return value;
    }
    if (whole.replace("-", "").length > MAX_INT_DIGITS) throw this.fail("integer has too many digits");
    this.at += token.length;
    return new Integer(token === "-0" ? "0" : token);
  }

  private hex4(): number {
    HEX4.lastIndex = this.at;
    const digits = HEX4.exec(this.text)?.[0];
    if (digits === undefined) throw this.fail("invalid escape");
    this.at += 4;
    return parseInt(digits, 16);
  }

  /** Each \u escape is one UTF-16 unit, so a pair joins itself and a lone surrogate stays as written. */
  private string(): string {
    let out = "";
    let from = ++this.at;
    for (;;) {
      const c = this.text[this.at];
      if (c === undefined) throw this.fail("unterminated string");
      if (c < " ") throw this.fail("control character in a string");
      if (c !== '"' && c !== "\\") {
        this.at++;
        continue;
      }
      out += this.text.slice(from, this.at++);
      if (c === '"') return out;
      const escape = this.text.charAt(this.at++);
      out += escape === "u" ? String.fromCharCode(this.hex4()) : this.unescape(escape);
      from = this.at;
    }
  }

  private unescape(escape: string): string {
    const plain = Object.hasOwn(ESCAPES, escape) ? ESCAPES[escape] : undefined;
    if (plain === undefined) throw this.fail("invalid escape");
    return plain;
  }
}

/** Order by code point; the default sort orders by UTF-16 unit, which puts U+1F600 before U+FF00. */
export function byCodePoint(a: string, b: string): number {
  const [left, right] = [Array.from(a), Array.from(b)];
  for (let i = 0; i < left.length && i < right.length; i++) {
    const gap = (left[i]?.codePointAt(0) ?? 0) - (right[i]?.codePointAt(0) ?? 0);
    if (gap !== 0) return gap;
  }
  return left.length - right.length;
}

/** json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True) over decoded values. */
export function canonical(value: Json): string {
  const out: string[] = [];
  // What is still to write, last first: a value, or text that is already written.
  const todo: ({ value: Json } | { text: string })[] = [{ value }];
  for (let next = todo.pop(); next; next = todo.pop()) {
    if ("text" in next) {
      out.push(next.text);
      continue;
    }
    const item = next.value;
    if (Array.isArray(item)) {
      out.push("[");
      todo.push({ text: "]" });
      for (let i = item.length - 1; i >= 0; i--) {
        todo.push({ value: item[i] ?? null });
        if (i > 0) todo.push({ text: "," });
      }
    } else if (isObject(item)) {
      out.push("{");
      todo.push({ text: "}" });
      const keys = [...item.keys()].sort(byCodePoint);
      for (let i = keys.length - 1; i >= 0; i--) {
        const key = keys[i] ?? "";
        todo.push({ value: item.get(key) ?? null });
        todo.push({ text: `${i > 0 ? "," : ""}${quote(key)}:` });
      }
    } else if (typeof item === "string") {
      out.push(quote(item));
    } else if (typeof item === "number") {
      out.push(floatText(item));
    } else {
      out.push(item instanceof Integer ? item.digits : String(item));
    }
  }
  return out.join("");
}

function quote(text: string): string {
  const escaped = text.replace(/["\\]|[^ -~]/g, (unit) =>
    SHORT.get(unit) ?? `\\u${unit.charCodeAt(0).toString(16).padStart(4, "0")}`);
  return `"${escaped}"`;
}

/** Python's repr: fixed notation for a decimal exponent from -4 to 15, else scientific. */
function floatText(value: number): string {
  const sign = value < 0 || Object.is(value, -0) ? "-" : "";
  const [mantissa = "0", power = "0"] = Math.abs(value).toExponential().split("e");
  const exponent = Number(power);
  if (exponent < -4 || exponent >= 16) {
    const size = String(Math.abs(exponent)).padStart(2, "0");
    return `${sign}${mantissa}e${exponent < 0 ? "-" : "+"}${size}`;
  }
  const digits = mantissa.replace(".", "");
  if (exponent < 0) return `${sign}0.${"0".repeat(-exponent - 1)}${digits}`;
  const whole = digits.slice(0, exponent + 1).padEnd(exponent + 1, "0");
  return `${sign}${whole}.${digits.slice(exponent + 1) || "0"}`;
}
