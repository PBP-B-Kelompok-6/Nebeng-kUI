from django.utils import timezone
from django.utils.html import strip_tags
from rest_framework import serializers

from .models import RidePost


class RidePostSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.username", read_only=True)
    seats_left = serializers.IntegerField(read_only=True)
    is_mine = serializers.SerializerMethodField()
    my_reservation_status = serializers.SerializerMethodField()
    pending_count = serializers.SerializerMethodField()
    kendaraan_name = serializers.SerializerMethodField()
    pickup_lat = serializers.SerializerMethodField()
    pickup_lon = serializers.SerializerMethodField()
    destination_lat = serializers.SerializerMethodField()
    destination_lon = serializers.SerializerMethodField()

    class Meta:
        model = RidePost
        fields = [
            "id",
            "author",
            "kendaraan",
            "kendaraan_name",
            "pickup_node",
            "destination_node",
            "pickup_point",
            "destination",
            "pickup_lat",
            "pickup_lon",
            "destination_lat",
            "destination_lon",
            "departure_time",
            "max_quota",
            "filled_quota",
            "seats_left",
            "status",
            "notes",
            "created_at",
            "is_mine",
            "my_reservation_status",
            "pending_count",
        ]
        read_only_fields = [
            "id",
            "pickup_point",
            "destination",
            "max_quota",
            "filled_quota",
            "status",
            "created_at",
        ]

    # ------------------------------------------------------------ validasi
    def validate(self, attrs):
        request = self.context.get("request")
        kendaraan = attrs.get("kendaraan")
        pickup_node = attrs.get("pickup_node")
        destination_node = attrs.get("destination_node")

        if self.instance is None:
            if kendaraan is None:
                raise serializers.ValidationError({"kendaraan": "Kendaraan wajib dipilih."})
            if pickup_node is None:
                raise serializers.ValidationError({"pickup_node": "Titik jemput wajib dipilih."})
            if destination_node is None:
                raise serializers.ValidationError({"destination_node": "Titik tujuan wajib dipilih."})

        if kendaraan is not None:
            if request and kendaraan.owner_id != request.user.id:
                raise serializers.ValidationError({"kendaraan": "Kendaraan bukan milikmu."})
            attrs["max_quota"] = max(kendaraan.capacity - 1, 1)


        if pickup_node is not None and destination_node is not None:
            if pickup_node.id == destination_node.id:
                raise serializers.ValidationError(
                    {"destination_node": "Tujuan tidak boleh sama dengan titik jemput."}
                )

        if pickup_node is not None:
            attrs["pickup_point"] = pickup_node.nama
        if destination_node is not None:
            attrs["destination"] = destination_node.nama

        return attrs

    def validate_notes(self, value):
        return strip_tags(value).strip()

    def validate_departure_time(self, value):
        if self.instance is None and value <= timezone.now():
            raise serializers.ValidationError("Waktu berangkat harus di masa depan.")
        return value

    # ------------------------------------------------- field hasil perhitungan
    def _user(self):
        request = self.context.get("request")
        if request is not None and request.user.is_authenticated:
            return request.user
        return None

    def get_kendaraan_name(self, obj):
        if not obj.kendaraan:
            return ""
        return f"{obj.kendaraan.name} ({obj.kendaraan.plate_number})"

    def get_pickup_lat(self, obj):
        return obj.pickup_node.lat if obj.pickup_node else None

    def get_pickup_lon(self, obj):
        return obj.pickup_node.lon if obj.pickup_node else None

    def get_destination_lat(self, obj):
        return obj.destination_node.lat if obj.destination_node else None

    def get_destination_lon(self, obj):
        return obj.destination_node.lon if obj.destination_node else None

    def get_is_mine(self, obj):
        user = self._user()
        return user is not None and obj.author_id == user.id

    def get_my_reservation_status(self, obj):
        reservations = getattr(obj, "my_res", None)
        if not reservations:
            return None
        return reservations[0].status

    def get_pending_count(self, obj):
        return getattr(obj, "pending_count", 0) if self.get_is_mine(obj) else 0
