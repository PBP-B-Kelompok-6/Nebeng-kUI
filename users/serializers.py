from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django.utils.html import strip_tags
from rest_framework import serializers

from users.models import User, Vehicle, normalize_plate
from users.models import validate_plate_number as check_plate_format
from users.rewards import (
    POINTS_PER_EXCHANGE, RUPIAH_PER_EXCHANGE, eco_state, format_rupiah,
)


class RegisterSerializer(serializers.ModelSerializer):
    password1 = serializers.CharField(write_only=True, style={"input_type": "password"})
    password2 = serializers.CharField(write_only=True, style={"input_type": "password"})

    class Meta:
        model = User
        fields = [
            "username", "email", "first_name", "last_name", "npm",
            "password1", "password2",
        ]

    def validate(self, attrs):
        if attrs["password1"] != attrs["password2"]:
            raise serializers.ValidationError(
                {"password2": "Konfirmasi password tidak cocok."}
            )
        # Objek User sementara agar validator "mirip username/email" ikut bekerja.
        candidate = User(
            username=attrs["username"],
            email=attrs["email"],
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
        )
        try:
            validate_password(attrs["password1"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password1": list(exc.messages)})
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password1")
        validated_data.pop("password2")
        return User.objects.create_user(password=password, **validated_data)


class UserProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="get_full_name", read_only=True)
    is_driver = serializers.BooleanField(read_only=True)

    # Ringkasan yang dipakai halaman Profil & Reward versi mobile.
    status_display = serializers.SerializerMethodField()
    role_display = serializers.SerializerMethodField()
    joined_display = serializers.SerializerMethodField()
    ride_count = serializers.SerializerMethodField()
    co2_saved = serializers.SerializerMethodField()
    balance_display = serializers.SerializerMethodField()
    points_per_exchange = serializers.SerializerMethodField()
    rupiah_per_exchange = serializers.SerializerMethodField()
    exchange_lots = serializers.SerializerMethodField()
    points_to_next = serializers.SerializerMethodField()
    progress_percent = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "username", "email", "first_name", "last_name", "full_name",
            "npm", "phone_number", "faculty", "bio", "profile_picture",
            "reward_points", "balance", "balance_display", "is_driver",
            "is_active", "status_display", "role_display", "date_joined",
            "joined_display", "ride_count", "co2_saved", "points_per_exchange",
            "rupiah_per_exchange", "exchange_lots", "points_to_next",
            "progress_percent",
        ]
        # reward_points, balance, dan data akun hanya berubah lewat logika server.
        read_only_fields = [
            "id", "username", "email", "reward_points", "balance", "is_active",
            "date_joined",
        ]

    def validate_first_name(self, value):
        return strip_tags(value).strip()

    def validate_last_name(self, value):
        return strip_tags(value).strip()

    def validate_faculty(self, value):
        return strip_tags(value).strip()

    def validate_bio(self, value):
        return strip_tags(value).strip()

    def get_status_display(self, obj):
        return "Aktif" if obj.is_active else "Nonaktif"

    def get_role_display(self, obj):
        if obj.is_driver:
            return "Pemberi & pencari tebengan"
        return "Pencari tebengan"

    def get_joined_display(self, obj):
        if not obj.date_joined:
            return "-"
        return timezone.localtime(obj.date_joined).strftime("%d %b %Y")

    def get_ride_count(self, obj):
        return obj.reward_logs.count()

    def get_co2_saved(self, obj):
        # Selaras dengan users.context_processors.co2_kalkulator.
        total = obj.reward_logs.count() * 0.5
        return int(total) if total.is_integer() else total

    def get_balance_display(self, obj):
        return format_rupiah(obj.balance)

    def get_points_per_exchange(self, obj):
        return POINTS_PER_EXCHANGE

    def get_rupiah_per_exchange(self, obj):
        return RUPIAH_PER_EXCHANGE

    def get_exchange_lots(self, obj):
        return eco_state(obj)["exchange_lots"]

    def get_points_to_next(self, obj):
        return eco_state(obj)["points_to_next"]

    def get_progress_percent(self, obj):
        return eco_state(obj)["progress_pct"]


class VehicleSerializer(serializers.ModelSerializer):
    # Dideklarasikan eksplisit supaya pelat dinormalisasi SEBELUM cek unique
    # ("b4567xyz" dan "B 4567 XYZ" dianggap pelat yang sama).
    plate_number = serializers.CharField(max_length=15)

    vehicle_type_display = serializers.SerializerMethodField()
    capacity_display = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        fields = [
            "id", "vehicle_type", "vehicle_type_display", "name",
            "plate_number", "capacity", "capacity_display",
            "created_at", "updated_at",
        ]
        # owner tidak ada di fields: diisi server dari request.user.
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_vehicle_type_display(self, obj):
        return obj.get_vehicle_type_display()

    def get_capacity_display(self, obj):
        return f"{obj.capacity} kursi"

    def validate_name(self, value):
        value = strip_tags(value).strip()
        if not value:
            raise serializers.ValidationError("Nama kendaraan tidak boleh kosong.")
        return value

    def validate_plate_number(self, value):
        plate = normalize_plate(value)
        try:
            check_plate_format(plate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

        duplicates = Vehicle.objects.filter(plate_number=plate)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("Pelat nomor ini sudah terdaftar.")
        return plate

    def validate(self, attrs):
        # Serializer tidak memanggil Vehicle.clean(), jadi aturan kapasitas dicek
        # di sini. Untuk PATCH, nilai yang tidak dikirim diambil dari instance lama.
        capacity = attrs.get("capacity", getattr(self.instance, "capacity", 1))
        if capacity < 1:
            raise serializers.ValidationError(
                {"capacity": "Kapasitas minimal 1 kursi."}
            )
        return attrs