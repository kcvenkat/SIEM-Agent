import base64
import json
import os
import ssl
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse
from urllib.request import HTTPError, Request, urlopen

from dotenv import load_dotenv

try:
    from tools.registry import Tool
except ImportError:
    from .registry import Tool


DEFAULT_MAX_SIZE = 100
DEFAULT_TIMEOUT_SECONDS = 30
MAX_QUERY_BYTES = 64 * 1024
MAX_QUERY_NODES = 200
MAX_QUERY_DEPTH = 8

ALLOWED_BOOL_KEYS = {
    "filter",
    "must",
    "must_not",
    "should",
    "minimum_should_match",
}
ALLOWED_CLAUSE_KEYS = {"filter", "must", "must_not", "should"}
ALLOWED_LEAF_TYPES = {
    "term",
    "terms",
    "match",
    "match_phrase",
    "wildcard",
    "regexp",
    "range",
    "exists",
}
ALLOWED_RANGE_KEYS = {
    "gt",
    "gte",
    "lt",
    "lte",
    "boost",
    "format",
    "relation",
    "time_zone",
}


def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool)) and not isinstance(value, (dict, list))


def _validate_field_name(field: Any) -> None:
    if not isinstance(field, str) or not field:
        raise ValueError("query leaf field names must be non-empty strings.")


def _validate_leaf_query(leaf: Any) -> None:
    if not isinstance(leaf, dict) or len(leaf) != 1:
        raise ValueError("query leaf must contain exactly one query type.")

    leaf_type, field_object = next(iter(leaf.items()))
    if leaf_type not in ALLOWED_LEAF_TYPES:
        raise ValueError(f"unsupported query leaf type: {leaf_type}.")
    if not isinstance(field_object, dict) or len(field_object) != 1:
        raise ValueError(f"{leaf_type} must be a field-name keyed object.")

    field_name, value = next(iter(field_object.items()))
    _validate_field_name(field_name)

    if leaf_type == "term":
        if not _is_scalar(value):
            raise ValueError("term value must be a string, number, or boolean.")
    elif leaf_type == "terms":
        if not isinstance(value, list) or not all(_is_scalar(item) for item in value):
            raise ValueError("terms value must be a list of strings, numbers, or booleans.")
    elif leaf_type in {"match", "match_phrase"}:
        if not _is_scalar(value):
            raise ValueError(f"{leaf_type} value must be a string, number, or boolean.")
    elif leaf_type in {"wildcard", "regexp"}:
        if not isinstance(value, str):
            raise ValueError(f"{leaf_type} value must be a string.")
    elif leaf_type == "range":
        if not isinstance(value, dict) or not value:
            raise ValueError("range value must be a non-empty object.")
        unknown_keys = set(value) - ALLOWED_RANGE_KEYS
        if unknown_keys:
            raise ValueError(
                f"unsupported range option: {sorted(unknown_keys)[0]}."
            )
        for range_value in value.values():
            if not _is_scalar(range_value):
                raise ValueError("range values must be scalar JSON values.")
    elif leaf_type == "exists":
        if field_name != "field" or not isinstance(value, str) or not value:
            raise ValueError("exists must use a non-empty field string.")


def _validate_query_dsl(query: Any) -> dict[str, Any]:
    if not isinstance(query, dict) or set(query) != {"bool"}:
        raise ValueError("root query must be exactly a bool query.")

    bool_object = query["bool"]
    if not isinstance(bool_object, dict):
        raise ValueError("bool query value must be an object.")

    unknown_keys = set(bool_object) - ALLOWED_BOOL_KEYS
    if unknown_keys:
        raise ValueError(f"unsupported bool query key: {sorted(unknown_keys)[0]}.")

    for clause_name in ALLOWED_CLAUSE_KEYS:
        if clause_name not in bool_object:
            continue
        clauses = bool_object[clause_name]
        if not isinstance(clauses, list):
            raise ValueError(f"bool.{clause_name} must be a list.")
        for leaf in clauses:
            _validate_leaf_query(leaf)

    if "minimum_should_match" in bool_object:
        minimum = bool_object["minimum_should_match"]
        if isinstance(minimum, bool):
            raise ValueError("minimum_should_match must be an integer or integer string.")
        if isinstance(minimum, int):
            return query
        if not isinstance(minimum, str) or not minimum:
            raise ValueError("minimum_should_match must be an integer or integer string.")
        digits = minimum[1:] if minimum.startswith("-") else minimum
        if not digits or not digits.isdigit():
            raise ValueError("minimum_should_match must be an integer or integer string.")

    return query


def _env(*names: str, default: str | None = None) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value is not None and value.strip():
            return value.strip()
    return default


def _load_environment() -> None:
    lucy_dir = Path(__file__).resolve().parent.parent
    load_dotenv(lucy_dir / ".env")
    load_dotenv(lucy_dir.parent / ".env")


def _count_query_nodes(value: Any, depth: int = 0) -> tuple[int, int]:
    if depth > MAX_QUERY_DEPTH:
        return 0, depth
    if isinstance(value, dict):
        count = 1
        deepest = depth
        for child in value.values():
            child_count, child_depth = _count_query_nodes(child, depth + 1)
            count += child_count
            deepest = max(deepest, child_depth)
        return count, deepest
    if isinstance(value, list):
        count = 1
        deepest = depth
        for child in value:
            child_count, child_depth = _count_query_nodes(child, depth + 1)
            count += child_count
            deepest = max(deepest, child_depth)
        return count, deepest
    return 1, depth


def _validate_resource_limits(
    query: Any,
    size: Any,
    source: Any,
    sort: Any,
) -> tuple[dict[str, Any], int]:
    query = _validate_query_dsl(query)

    try:
        encoded_query = json.dumps(query, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("query must contain JSON-serializable values.") from exc
    if len(encoded_query) > MAX_QUERY_BYTES:
        raise ValueError("query exceeds the 64 KB request limit.")

    node_count, depth = _count_query_nodes(query)
    if node_count > MAX_QUERY_NODES:
        raise ValueError("query exceeds the 200-node limit.")
    if depth > MAX_QUERY_DEPTH:
        raise ValueError("query exceeds the maximum nesting depth.")

    if isinstance(size, bool) or not isinstance(size, int):
        raise ValueError("size must be an integer.")
    if size < 0:
        raise ValueError("size cannot be negative.")

    max_size = DEFAULT_MAX_SIZE
    configured_max = _env(
        "WAZUH_INDEXER_MAX_QUERY_SIZE",
        "WAZUH_TELEMETRY_MAX_SIZE",
    )
    if configured_max:
        try:
            max_size = int(configured_max)
        except ValueError as exc:
            raise ValueError("WAZUH_INDEXER_MAX_QUERY_SIZE must be an integer.") from exc
        if max_size < 1 or max_size > 1000:
            raise ValueError("WAZUH_INDEXER_MAX_QUERY_SIZE must be between 1 and 1000.")

    effective_size = min(size, max_size)

    if source is not None:
        if not isinstance(source, (str, bool, list, dict)):
            raise ValueError("source must be a field string, boolean, list, or OpenSearch _source object.")
    if sort is not None:
        if not isinstance(sort, (str, dict, list)):
            raise ValueError("sort must be a string, object, or list.")

    return query, effective_size


def _validate_indexer_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        raise ValueError("Wazuh Indexer URL must use HTTPS.")
    if not parsed.hostname:
        raise ValueError("Wazuh Indexer URL is missing a hostname.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Wazuh Indexer URL must not contain credentials, query parameters, or fragments.")
    return url.rstrip("/")


def _ssl_context() -> ssl.SSLContext:
    verify_tls = _env(
        "WAZUH_INDEXER_VERIFY_TLS",
        "WAZUH_INDEXER_SSL_VERIFY",
        "WAZUH_VERIFY_SSL",
        default="true",
    )
    verify = verify_tls.lower() not in {"0", "false", "no", "off"}

    if not verify:
        return ssl._create_unverified_context()

    ca_bundle = _env(
        "WAZUH_INDEXER_CA_BUNDLE",
        "WAZUH_INDEXER_CA_CERT",
        "WAZUH_INDEXER_TLS_CA",
    )
    if ca_bundle:
        return ssl.create_default_context(cafile=ca_bundle)
    return ssl.create_default_context()


def query_telemetry(
    query: dict[str, Any],
    size: int = 10,
    source: Any = None,
    sort: Any = None,
) -> dict[str, Any]:
    _load_environment()
    try:
        query, effective_size = _validate_resource_limits(query, size, source, sort)

        indexer_url = _env("WAZUH_INDEXER_URL", "WAZUH_INDEXER_HOST")
        index_pattern = _env(
            "WAZUH_INDEXER_INDEX",
            "WAZUH_INDEXER_INDEX_PATTERN",
            "WAZUH_TELEMETRY_INDEX_PATTERN",
        )
        username = _env("WAZUH_INDEXER_USERNAME", "WAZUH_USERNAME")
        password = _env("WAZUH_INDEXER_PASSWORD", "WAZUH_PASSWORD")

        if not indexer_url:
            raise ValueError("Wazuh Indexer is not configured: set WAZUH_INDEXER_URL.")
        if not index_pattern:
            raise ValueError("Wazuh event index is not configured: set WAZUH_INDEXER_INDEX.")
        if not username or password is None:
            raise ValueError(
                "Wazuh Indexer credentials are not configured: set "
                "WAZUH_INDEXER_USERNAME and WAZUH_INDEXER_PASSWORD."
            )

        indexer_url = _validate_indexer_url(indexer_url)
        encoded_pattern = quote(index_pattern, safe="*,")
        search_url = f"{indexer_url}/{encoded_pattern}/_search"

        body: dict[str, Any] = {
            "query": query,
            "size": effective_size,
        }
        if source is not None:
            body["_source"] = source
        if sort is not None:
            body["sort"] = sort

        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = Request(
            search_url,
            data=payload,
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": "Basic "
                + base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii"),
            },
        )

        timeout = DEFAULT_TIMEOUT_SECONDS
        configured_timeout = _env("WAZUH_INDEXER_TIMEOUT_SECONDS")
        if configured_timeout:
            try:
                timeout = int(configured_timeout)
            except ValueError as exc:
                raise ValueError("WAZUH_INDEXER_TIMEOUT_SECONDS must be an integer.") from exc
            if timeout < 1 or timeout > 120:
                raise ValueError("WAZUH_INDEXER_TIMEOUT_SECONDS must be between 1 and 120.")

        with urlopen(request, timeout=timeout, context=_ssl_context()) as response:
            response_body = response.read()
            search_result = json.loads(response_body.decode("utf-8"))

        if not isinstance(search_result, dict):
            raise ValueError("Wazuh Indexer returned an invalid search response.")

        hits_section = search_result.get("hits")
        raw_hits = hits_section.get("hits", []) if isinstance(hits_section, dict) else []
        if not isinstance(raw_hits, list):
            raw_hits = []

        total = hits_section.get("total") if isinstance(hits_section, dict) else None
        if isinstance(total, dict):
            total_value = total.get("value")
        else:
            total_value = total

        return {
            "success": True,
            "data": {
                "took": search_result.get("took"),
                "timed_out": search_result.get("timed_out", False),
                "total": total_value,
                "hits": raw_hits,
                "events": [
                    hit.get("_source")
                    for hit in raw_hits
                    if isinstance(hit, dict) and "_source" in hit
                ],
            },
            "error": None,
        }
    except HTTPError as exc:
        return {
            "success": False,
            "data": None,
            "error": f"Wazuh Indexer search failed with HTTP {exc.code}.",
        }
    except (json.JSONDecodeError, UnicodeDecodeError, OSError, ssl.SSLError, ValueError) as exc:
        return {
            "success": False,
            "data": None,
            "error": f"Wazuh telemetry query failed: {exc}",
        }


QUERY_TELEMETRY_TOOL = Tool(
    name="query_telemetry",
    description=(
        "Search Wazuh event telemetry using native OpenSearch Query DSL. "
        "The target index, credentials, and TLS settings come from trusted configuration."
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "object",
                "description": "Root bool query using only the supported native OpenSearch DSL clauses and leaves.",
                "required": ["bool"],
                "properties": {
                    "bool": {
                        "type": "object",
                        "properties": {
                            "filter": {"$ref": "#/$defs/leafClauseList"},
                            "must": {"$ref": "#/$defs/leafClauseList"},
                            "must_not": {"$ref": "#/$defs/leafClauseList"},
                            "should": {"$ref": "#/$defs/leafClauseList"},
                            "minimum_should_match": {
                                "anyOf": [
                                    {"type": "integer"},
                                    {"type": "string", "pattern": "^-?[0-9]+$"},
                                ]
                            },
                        },
                        "additionalProperties": False,
                    }
                },
                "additionalProperties": False,
            },
            "size": {
                "type": "integer",
                "minimum": 0,
                "maximum": 1000,
                "default": 10,
                "description": "Maximum number of events to return.",
            },
            "source": {
                "description": "Controls returned event fields; translated to OpenSearch _source.",
                "anyOf": [
                    {"type": "boolean"},
                    {"type": "string"},
                    {"type": "array", "items": {"type": "string"}},
                    {"type": "object"},
                ],
            },
            "sort": {
                "description": "Optional OpenSearch sort string, object, or list.",
                "anyOf": [
                    {"type": "string"},
                    {"type": "object"},
                    {"type": "array"},
                ],
            },
        },
        "required": ["query"],
        "additionalProperties": False,
        "$defs": {
            "leafClauseList": {
                "type": "array",
                "items": {
                    "type": "object",
                    "minProperties": 1,
                    "maxProperties": 1,
                    "properties": {
                        "term": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": {"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "boolean"}]}},
                        "terms": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": {"type": "array", "items": {"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "boolean"}]}}},
                        "match": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": {"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "boolean"}]}},
                        "match_phrase": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": {"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "boolean"}]}},
                        "wildcard": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": {"type": "string"}},
                        "regexp": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": {"type": "string"}},
                        "range": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": {"type": "object", "minProperties": 1}},
                        "exists": {
                            "type": "object",
                            "required": ["field"],
                            "properties": {"field": {"type": "string", "minLength": 1}},
                            "additionalProperties": False,
                        },
                    },
                    "additionalProperties": False,
                },
            },
        },
    },
    implementation=query_telemetry,
)