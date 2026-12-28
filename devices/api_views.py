from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Device


@api_view(["POST"])
def pair_device(request):
    """
    Called by the phone once, during setup.

    Body: {"pairing_code": "ABCD2345", "model_name": "...", "sim_number": "..."}
    Returns the long-lived secrets the app stores.
    """
    code = (request.data.get("pairing_code") or "").strip().upper()
    if not code:
        return Response({"detail": "pairing_code required."}, status=400)

    try:
        device = Device.objects.get(pairing_code=code)
    except Device.DoesNotExist:
        return Response({"detail": "Invalid pairing code."}, status=404)

    if not device.pairing_valid():
        return Response({"detail": "Pairing code expired. Generate a new one."}, status=410)

    device.complete_pairing(
        model_name=request.data.get("model_name", ""),
        sim_number=request.data.get("sim_number", ""),
    )

    return Response(
        {
            "device_id": str(device.device_id),
            "api_key": device.api_key,
            "hmac_secret": device.hmac_secret,
            "name": device.name,
            "server_time": int(timezone.now().timestamp()),
        },
        status=status.HTTP_200_OK,
    )
