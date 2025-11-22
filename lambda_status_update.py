import os
import json
import random
from datetime import datetime, timezone

import boto3

dynamodb = boto3.resource("dynamodb")

SCREENINGS_TABLE_NAME = os.environ["SCREENINGS_TABLE"]
EVENTS_TABLE_NAME = os.environ["EVENTS_TABLE"]

screenings_table = dynamodb.Table(SCREENINGS_TABLE_NAME)
events_table = dynamodb.Table(EVENTS_TABLE_NAME)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def lambda_handler(event, context):
    """
    Event from Step Functions, e.g.:
    {
      "screeningId": "...",
      "newStatus": "IN_QUEUE",
      "message": "Job added to screening queue."
    }

    Or final state:
    {
      "screeningId": "...",
      "finalize": true
    }
    """
    print("Event:", event)

    screening_id = event.get("screeningId")
    if not screening_id:
        return {"ok": False, "error": "screeningId required"}

    now = iso_now()

    # Final state: randomly COMPLETE or FAIL (for demo)
    if event.get("finalize"):
        new_status = "COMPLETED" if random.random() < 0.85 else "FAILED"
        msg = (
            "Screening completed successfully."
            if new_status == "COMPLETED"
            else "Screening failed due to simulated error."
        )
    else:
        new_status = event.get("newStatus")
        msg = event.get("message", "")

    # Update main screening item
    screenings_table.update_item(
        Key={"id": screening_id},
        UpdateExpression="SET #s = :s, updatedAt = :u",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":s": new_status,
            ":u": now
        },
    )

    # Insert an event row
    events_table.put_item(
        Item={
            "screeningId": screening_id,
            "createdAt": now,
            "eventType": "STATUS_CHANGE",
            "message": f"Status changed to {new_status}. {msg}",
        }
    )

    return {
        "ok": True,
        "screeningId": screening_id,
        "newStatus": new_status,
    }
