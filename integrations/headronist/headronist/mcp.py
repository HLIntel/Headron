"""Minimal stateless MCP JSON-RPC dispatch. No SDK, network, or writes."""

import json
from pathlib import Path

from . import assets, composition, discover, intake, quality_gate, receipt, registry, visuals

INTAKE_SCHEMA = json.loads(
    (Path(__file__).resolve().parent.parent / "contracts/intake.v1.schema.json").read_text(encoding="utf-8")
)

TOOLS = [
    {
        "name": "design_discover",
        "description": "Search the local catalog by route ID, label, alias or tags. Returns priority-ordered matches, total and truncation flag. Pass a result ID to design_inspect for its source paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "description": "Space-separated terms that must all match, ignoring case. Empty lists all routes.",
                    "type": "string",
                },
                "group": {
                    "description": "Catalog group, such as experience or automation. Omit to search every group.",
                    "type": "string",
                },
                "limit": {"description": "Maximum matches to return, from 1 to 50. Defaults to 12.", "type": "integer"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "design_inspect",
        "description": "Resolve a known route ID or alias to its canonical paths, status and design policy. Use design_discover first when you only have keywords.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "route": {"description": "Registered route ID or alias, such as multiview.", "type": "string"}
            },
            "required": ["route"],
            "additionalProperties": False,
        },
    },
    {
        "name": "design_intake",
        "description": "Map a design brief to routes, checks and source paths. Use when the task and target are known. The caller implements and reviews the design.",
        "inputSchema": INTAKE_SCHEMA,
    },
    {
        "name": "design_recommend_assets",
        "description": "Select asset sources for a design brief. Returns candidate sources, licensing notes and selection guidance from the local catalog. No assets are downloaded.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "intent": {
                    "description": "Describe the subject and intended use in 1 to 600 characters.",
                    "type": "string",
                },
                "kind": {
                    "description": "Asset category or alias such as photo, hero or product-ui. Defaults to auto classification.",
                    "type": "string",
                },
                "offline": {
                    "description": "Defaults to true. Set false to include catalog entries for online sources.",
                    "type": "boolean",
                },
            },
            "required": ["intent"],
            "additionalProperties": False,
        },
    },
    {
        "name": "design_visual_prompt",
        "description": "Prepare an image brief with prompt text, composition constraints and reference notes for a separate image provider. Returns the brief without generating an image.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "description": "Visual type: hero, background, illustration, diagram, logo, social or icon.",
                    "type": "string",
                },
                "intent": {
                    "description": "Describe the subject and desired outcome in 4 to 1200 characters.",
                    "type": "string",
                },
                "audience": {"description": "Intended viewer. Defaults to general.", "type": "string"},
                "palette": {"description": "Color direction. Defaults to brand.", "type": "string"},
                "aspect_ratio": {
                    "description": "Canvas ratio: 1:1, 4:5, 9:16, 16:9 (default), 3:2 or 21:9.",
                    "type": "string",
                },
                "style": {"description": "Art direction for the brief.", "type": "string"},
                "text": {
                    "description": "Exact strings to retain in the brief.",
                    "type": "array",
                    "maxItems": 8,
                    "items": {"type": "string", "maxLength": 120},
                },
                "references": {
                    "description": "Reference notes supplied as text. Links are not fetched.",
                    "type": "array",
                    "maxItems": 5,
                    "items": {"type": "string", "maxLength": 300},
                },
                "constraints": {
                    "description": "Creative requirements such as crop or reserved space.",
                    "type": "array",
                    "maxItems": 12,
                    "items": {"type": "string", "maxLength": 300},
                },
            },
            "required": ["kind", "intent"],
            "additionalProperties": False,
        },
    },
    {
        "name": "design_graph_guidance",
        "description": "Choose a chart encoding for a data shape and analytical goal. Returns a chart brief for the caller to render.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "data_shape": {
                    "description": "Structure of the data to visualize.",
                    "type": "string",
                    "enum": list(visuals.DATA_SHAPES),
                },
                "purpose": {
                    "description": "Analytical goal. Defaults to comparison.",
                    "type": "string",
                    "enum": visuals.graph_purposes(),
                },
                "audience": {
                    "description": "Intended reader. Defaults to general.",
                    "type": "string",
                    "enum": list(visuals.AUDIENCES),
                },
            },
            "required": ["data_shape"],
            "additionalProperties": False,
        },
    },
    {
        "name": "design_composition_check",
        "description": "Review supplied HTML for repeated cards, competing headings and phone viewport traps. Returns advisory findings. Use design_quality_check for static surface and contrast checks.",
        "inputSchema": {
            "type": "object",
            "properties": {"html": {"description": "HTML source to inspect, supplied inline.", "type": "string"}},
            "required": ["html"],
            "additionalProperties": False,
        },
    },
    {
        "name": "design_quality_check",
        "description": "Check supplied HTML and CSS for static surface issues, or supply a foreground/background pair for contrast. In a full checkout, empty arguments audit the design catalog and examples. Browser rendering requires a separate check.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "html": {"description": "Inline HTML for the surface check.", "type": "string"},
                "css": {"description": "Inline CSS to inspect with html.", "type": "string"},
                "foreground": {
                    "description": "Opaque #RRGGBB foreground. Supply with background.",
                    "type": "string",
                    "pattern": "^#[0-9a-fA-F]{6}$",
                },
                "background": {
                    "description": "Opaque #RRGGBB background. Supply with foreground.",
                    "type": "string",
                    "pattern": "^#[0-9a-fA-F]{6}$",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "design_verify_receipt",
        "description": "Check the internal consistency of a Headronist design receipt and its canonical digests. Returns ok and findings. Use for design receipts; signer identity and fresh execution require separate evidence.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "receipt": {
                    "description": "Complete Headronist design receipt JSON object, including checks, verdict and digests.",
                    "type": "object",
                }
            },
            "required": ["receipt"],
            "additionalProperties": False,
        },
    },
]

READ_ONLY_ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}

TOOL_SCHEMAS = {tool["name"]: tool["inputSchema"] for tool in TOOLS}


def _validate(value, schema, path="arguments"):
    """Validate the JSON Schema keywords used by the published tool inputs."""
    kind = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int}
    if kind and (not isinstance(value, types[kind]) or (kind == "integer" and isinstance(value, bool))):
        raise ValueError(f"{path} must be {kind}")
    if "const" in schema and value != schema["const"]:
        raise ValueError(f"{path} has unsupported value")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path} has unsupported value")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and value.keys() - properties.keys():
            raise ValueError(f"{path} contains unknown fields")
        if set(schema.get("required", [])) - value.keys():
            raise ValueError(f"{path} is missing required fields")
        for key, item in value.items():
            if key in properties:
                _validate(item, properties[key], f"{path}.{key}")
    if isinstance(value, (str, list)):
        low = schema.get("minLength" if isinstance(value, str) else "minItems", 0)
        high = schema.get("maxLength" if isinstance(value, str) else "maxItems")
        if len(value) < low or (high is not None and len(value) > high):
            raise ValueError(f"{path} has invalid length")
    if isinstance(value, list) and "items" in schema:
        for item in value:
            _validate(item, schema["items"], path + "[]")


def dispatch(message):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {
            "jsonrpc": "2.0",
            "id": message.get("id") if isinstance(message, dict) else None,
            "error": {"code": -32600, "message": "Invalid Request"},
        }
    method = message.get("method")
    ident = message.get("id")
    if method == "notifications/initialized":
        return None
    if "id" not in message:
        return None
    try:
        if method == "initialize":
            result = {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "headronist-design", "version": "0.1.0"},
                "instructions": receipt.CORE_HANDOFF,
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [dict(tool, annotations=READ_ONLY_ANNOTATIONS) for tool in TOOLS]}
        elif method == "tools/call":
            params = message.get("params", {})
            if not isinstance(params, dict):
                raise ValueError("Invalid params")
            name = params.get("name")
            args = params.get("arguments", {})
            if not isinstance(args, dict):
                raise ValueError("Invalid arguments")
            if not isinstance(name, str) or name not in TOOL_SCHEMAS:
                raise ValueError("Unknown tool")
            _validate(args, TOOL_SCHEMAS[name])
            if name == "design_discover":
                if set(args) - {"query", "group", "limit"}:
                    raise ValueError("Unknown arguments")
                data = discover.discover(args.get("query", ""), args.get("group"), args.get("limit", 12))
            elif name == "design_inspect":
                if set(args) != {"route"} or not isinstance(args["route"], str):
                    raise ValueError("route required")
                data = registry.inspect(args["route"], registry.load())
            elif name == "design_intake":
                data = intake.route(args)
            elif name == "design_recommend_assets":
                if not isinstance(args.get("intent"), str):
                    raise ValueError("intent required")
                data = assets.recommend(
                    args["intent"], kind=args.get("kind", "auto"), offline=args.get("offline", True)
                )
            elif name == "design_visual_prompt":
                if not isinstance(args.get("kind"), str) or not isinstance(args.get("intent"), str):
                    raise ValueError("kind and intent required")
                data = visuals.build_prompt(
                    kind=args["kind"],
                    intent=args["intent"],
                    audience=args.get("audience", "general"),
                    palette=args.get("palette", "brand"),
                    aspect_ratio=args.get("aspect_ratio", "16:9"),
                    style=args.get("style", "premium restrained"),
                    text=args.get("text"),
                    references=args.get("references"),
                    constraints=args.get("constraints"),
                )
            elif name == "design_graph_guidance":
                if not isinstance(args.get("data_shape"), str):
                    raise ValueError("data_shape required")
                data = visuals.recommend_graph(
                    data_shape=args["data_shape"],
                    purpose=args.get("purpose", "comparison"),
                    audience=args.get("audience", "general"),
                )
            elif name == "design_composition_check":
                if not isinstance(args.get("html"), str):
                    raise ValueError("html required")
                data = composition.analyze(args["html"])
            elif name == "design_quality_check":
                html = args.get("html")
                css = args.get("css", "")
                fg = args.get("foreground")
                bg = args.get("background")
                if "css" in args and html is None:
                    raise ValueError("css requires html")
                if not args:
                    if not (quality_gate.ROOT / "examples").is_dir():
                        raise ValueError("Repository audit requires a full checkout; supply HTML or a color pair here.")
                    data = quality_gate.audit()
                else:
                    data = {"ok": True, "errors": []}
                    if html is not None:
                        surface = quality_gate.check_html_surface("input.html", html, css)
                        data["surface"] = surface
                        data["errors"].extend(surface["errors"])
                    if (fg is None) != (bg is None):
                        raise ValueError("foreground and background must both be provided")
                    if fg is not None:
                        ratio = quality_gate.contrast(fg, bg)
                        data["contrast"], data["wcag"] = ratio, quality_gate.wcag(ratio)
                        if not data["wcag"]["aa_normal"]:
                            floor = quality_gate.WCAG_FLOORS["aa_normal"]
                            large = "passes" if data["wcag"]["aa_large"] else "also fails"
                            data["errors"].append(
                                f"contrast {ratio}:1 is below WCAG AA {floor}:1 for normal text; it {large} the large-text floor"
                            )
                    data["ok"] = not data["errors"]
            elif name == "design_verify_receipt":
                data = receipt.verify_receipt(args["receipt"])
            else:
                raise ValueError("Unknown tool")
            result = {
                "content": [{"type": "text", "text": json.dumps(data, sort_keys=True, separators=(",", ":"))}],
                "isError": False,
            }
            if isinstance(data, dict):  # structured clients read this; the text block serves the rest
                result["structuredContent"] = data
        else:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "Method not found"}}
        return {"jsonrpc": "2.0", "id": ident, "result": result}
    except (ValueError, KeyError, TypeError) as exc:
        if method == "tools/call":
            return {
                "jsonrpc": "2.0",
                "id": ident,
                "result": {"content": [{"type": "text", "text": str(exc)}], "isError": True},
            }
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": str(exc)}}
    except Exception:  # a tool bug answers this request; it never takes the server down
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32603, "message": "Internal error"}}
