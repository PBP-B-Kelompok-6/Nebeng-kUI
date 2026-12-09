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

    class Meta:
        model = RidePost
        fields = [
            "id",
            "author",
            "pickup_point",
            "destination",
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
        # filled_quota & status diatur server (alur reservasi), bukan klien.
        read_only_fields = ["id", "filled_quota", "status", "created_at"]

    # ------------------------------------------------------------ validasi
    def _clean_required_text(self, value, label):
        value = strip_tags(value).strip()
        if not value:
            raise serializers.ValidationError(
                f"{label} tidak boleh kosong atau hanya berisi tag HTML."
            )
        return value

    def validate_pickup_point(self, value):
        return self._clean_required_text(value, "Titik jemput")

    def validate_destination(self, value):
        return self._clean_required_text(value, "Tujuan")

    def validate_notes(self, value):
        return strip_tags(value).strip()

    def validate_max_quota(self, value):
        if not 1 <= value <= 6:
            raise serializers.ValidationError("Kuota harus antara 1 sampai 6.")
        return value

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

    def get_is_mine(self, obj):
        user = self._user()
        return user is not None and obj.author_id == user.id

    def get_my_reservation_status(self, obj):
        # Diisi lewat Prefetch(to_attr="my_res") di api_views.
        reservations = getattr(obj, "my_res", None)
        if not reservations:
            return None
        return reservations[0].status

    def get_pending_count(self, obj):
        # Jumlah permintaan "Join" yang menunggu; hanya relevan untuk pemilik post.
        return getattr(obj, "pending_count", 0) if self.get_is_mine(obj) else 0