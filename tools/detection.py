from dataclasses import dataclass
try:
    from LUCY.tools.registry import Tool
except ImportError:
    from tools.registry import Tool
from pydantic import BaseModel

class RuleField(BaseModel):
    field: str
    modifier: str
    values: list[str]

@dataclass
class SIEMContext:
    product: str
    integration: str
    category: str
    available_fields: list[str]
    sample_fields: list[str]

class Selection(BaseModel):
    name: str
    fields: list[RuleField]


class RuleDraft(BaseModel):
    title: str
    description: str
    product: str
    level: str
    selections: list[Selection]
    condition: str
    falsepositives: list[str]

def create_rule(title: str, description: str, product: str, level: str, selections: list[dict], condition: str, falsepositives: list[str]) -> dict:

    selection_objects = []

    for selection in selections:
        field_objects = []
        for field in selection["fields"]:
            field_objects.append(RuleField(field =field["field"], modifier=field["modifier"], values=field["values"]))
        selection_objects.append(Selection(name=selection["name"], fields=field_objects))
    draft = RuleDraft(
        title=title,
        description=description,
        product=product,
        level=level,
        selections=selection_objects,
        condition=condition,
        falsepositives=falsepositives
    )

    #TODO: Remove print statement after rule verification
    print("\n=== RULE DRAFT CREATED ===")
    print(draft.model_dump())
    print("==========================\n")

    return {
        "success": True,
        "data": draft.model_dump(),
        "error": None
    }

def get_available_fields() -> list[str]:
    # TODO: Remove hardcoded fields and fetch from Wazuh API or configuration once testing is complete
    return [
        "process.name",
        "event.code",
    ]

CREATE_RULE_TOOL = Tool(
    name="create_rule",
    description="Create a new detection rule.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "description": {"type": "string"},
            "product": {"type": "string"},
            "level": {"type": "string"},
            "selections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "fields": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "field": {"type": "string"},
                                    "modifier": {"type": "string"},
                                    "values": {
                                        "type": "array",
                                        "items": {"type": "string"}
                                    }
                                },
                                "required": ["field", "modifier", "values"],
                                "additionalProperties": False
                            }
                        }
                    },
                    "required": ["name", "fields"],
                    "additionalProperties": False
                }
            },
            "condition": {"type": "string"},
            "falsepositives": {
                "type": "array",
                "items": {"type": "string"}
            }
        },
        "required": ["title", "description", "product", "level", 
                     "selections", "condition", "falsepositives"],
    },
    implementation=create_rule,
)