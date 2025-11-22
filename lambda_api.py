import os
import json
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key

dynamodb = boto3.resource("dynamodb")

SCREENINGS_TABLE_NAME = os.environ["SCREENINGS_TABLE"]
EVENTS_TABLE_NAME = os.environ["EVENTS_TABLE"]

screenings_table = dynamodb.Table(SCREENINGS_TABLE_NAME)
events_table = dynamodb.Table(EVENTS_TABLE_NAME)
stepfunctions = boto3.client("stepfunctions")
STATE_MACHINE_ARN = os.environ["STATE_MACHINE_ARN"]

def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps(body),
    }


def lambda_handler(event, context):
    """
    Entry point for API Gateway proxy.
    Routes based on httpMethod + path.
    """
    try:
        http_method = event.get("httpMethod")
        path = event.get("path", "")
        path_params = event.get("pathParameters") or {}
        query_params = event.get("queryStringParameters") or {}
        body = event.get("body")

        if http_method == "POST" and path == "/screenings":
            payload = json.loads(body or "{}")
            return create_screening(payload)

        if http_method == "GET" and path == "/screenings":
            return list_screenings(query_params)

        if http_method == "GET" and path.startswith("/screenings/"):
            screening_id = path_params.get("id")
            return get_screening(screening_id)

        return response(404, {"message": "Not found"})

    except Exception as e:
        print("ERROR:", e)
        return response(500, {"message": "Internal server error"})


def create_screening(payload: dict) -> dict:
    now = iso_now()
    screening_id = uuid.uuid4().hex

    target = payload.get("target") or {}

    item = {
        "id": screening_id,
        "userId": str(payload.get("user_id", "1")),
        "targetName": target.get("name"),
        "targetType": target.get("type"),
        "targetExternalId": target.get("external_id"),
        "targetOrganism": target.get("organism"),
        "libraryId": str(payload.get("library_id")),
        "libraryName": payload.get("library_name", "LeadFactory Core Set"),
        "screeningType": payload.get("screening_type"),
        "priority": payload.get("priority", "MEDIUM"),
        "requestedCompute": payload.get("requested_compute", "MEDIUM"),
        "notes": payload.get("notes", ""),
        "status": "SUBMITTED",
        "createdAt": now,
        "updatedAt": now,
    }

    screenings_table.put_item(Item=item)

    events_table.put_item(
        Item={
            "screeningId": screening_id,
            "createdAt": now,
            "eventType": "STATUS_CHANGE",
            "message": "Status changed to SUBMITTED.",
        }
    )

    shaped = shape_screening_item(item)
    stepfunctions.start_execution(
        stateMachineArn=STATE_MACHINE_ARN,
        input=json.dumps({"screeningId": screening_id})
    )
    return response(201, shaped)


def list_screenings(query_params: dict) -> dict:
    res = screenings_table.scan(Limit=100)
    items = res.get("Items", [])
    shaped = [shape_screening_item(it) for it in items]

    return response(
        200,
        {
            "items": shaped,
            "total": len(shaped),
        },
    )


def get_screening(screening_id: str | None) -> dict:
    if not screening_id:
        return response(400, {"message": "id required"})

    res = screenings_table.get_item(Key={"id": screening_id})
    item = res.get("Item")
    if not item:
        return response(404, {"message": "Not found"})

    events_res = events_table.query(
        KeyConditionExpression=Key("screeningId").eq(screening_id),
        ScanIndexForward=True,
    )
    events = events_res.get("Items", []) or []

    shaped = shape_screening_item(item)
    shaped["user"] = {
        "id": item.get("userId"),
        "name": "Dr. Alice",  # placeholder
    }
    shaped["events"] = [
        {
            "id": f"{ev['screeningId']}:{ev['createdAt']}",
            "event_type": ev.get("eventType"),
            "message": ev.get("message"),
            "created_at": ev.get("createdAt"),
        }
        for ev in events
    ]

    return response(200, shaped)


def shape_screening_item(item: dict) -> dict:
    return {
        "id": item.get("id"),
        "target": {
            "id": None,
            "name": item.get("targetName"),
            "type": item.get("targetType"),
            "external_id": item.get("targetExternalId"),
            "organism": item.get("targetOrganism"),
        },
        "library": {
            "id": item.get("libraryId"),
            "name": item.get("libraryName"),
            "size": item.get("librarySize"),
            "description": item.get("libraryDescription"),
        },
        "screening_type": item.get("screeningType"),
        "priority": item.get("priority"),
        "requested_compute": item.get("requestedCompute"),
        "status": item.get("status"),
        "notes": item.get("notes"),
        "created_at": item.get("createdAt"),
        "updated_at": item.get("updatedAt"),
    }