"""Test endpoint DRF untuk modul Profil, Kendaraan, dan Reward mobile.

Jalankan dengan: python manage.py test users
"""
import json

from django.test import TestCase
from django.urls import reverse

from users.models import Redemption, User, Vehicle
from users.rewards import POINTS_PER_EXCHANGE, RUPIAH_PER_EXCHANGE

PASSWORD = "rahasia12345"


def make_user(username="andrew", **extra):
    return User.objects.create_user(
        username=username,
        email=f"{username}@ui.ac.id",
        password=PASSWORD,
        **extra,
    )


class ProfileApiTest(TestCase):
    def setUp(self):
        self.user = make_user(
            first_name="Andrew",
            last_name="Chandra",
            npm="2506656431",
            faculty="Fakultas Ilmu Komputer",
            balance=7500,
        )
        self.user.add_reward_points(50, reason="Uji", reference="test:profile")
        self.client.force_login(self.user)
        self.url = reverse("api:profile")

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_returns_fields_for_profile_and_reward_page(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data["full_name"], "Andrew Chandra")
        self.assertEqual(data["npm"], "2506656431")
        self.assertEqual(data["reward_points"], 50)
        self.assertEqual(data["balance"], 7500)
        self.assertEqual(data["balance_display"], "Rp 7.500")
        self.assertEqual(data["status_display"], "Aktif")
        self.assertEqual(data["role_display"], "Pencari tebengan")
        self.assertEqual(data["ride_count"], 1)
        self.assertEqual(data["co2_saved"], 0.5)
        self.assertEqual(data["points_per_exchange"], POINTS_PER_EXCHANGE)
        self.assertEqual(data["rupiah_per_exchange"], RUPIAH_PER_EXCHANGE)
        self.assertEqual(data["exchange_lots"], 0)
        self.assertEqual(data["points_to_next"], 50)
        self.assertEqual(data["progress_percent"], 50)
        self.assertIn("date_joined", data)
        self.assertIn("joined_display", data)

    def test_role_is_driver_after_adding_vehicle(self):
        Vehicle.objects.create(
            owner=self.user,
            vehicle_type="motor",
            name="Honda Vario 125",
            plate_number="B 4567 XYZ",
            capacity=1,
        )
        response = self.client.get(self.url)
        self.assertEqual(
            response.json()["role_display"],
            "Pemberi & pencari tebengan",
        )

    def test_patch_updates_editable_fields_only(self):
        response = self.client.patch(
            self.url,
            data=json.dumps({
                "first_name": "Budi",
                "faculty": "Fakultas Teknik",
                "balance": 999999,
                "reward_points": 999999,
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Budi")
        self.assertEqual(self.user.faculty, "Fakultas Teknik")
        self.assertEqual(self.user.balance, 7500)
        self.assertEqual(self.user.reward_points, 50)


class VehicleApiTest(TestCase):
    def setUp(self):
        self.user = make_user()
        self.other = make_user("lain")
        Vehicle.objects.create(
            owner=self.other,
            vehicle_type="mobil",
            name="Toyota Yaris",
            plate_number="D 1234 AB",
            capacity=3,
        )
        self.client.force_login(self.user)

    def payload(self, **override):
        data = {
            "vehicle_type": "motor",
            "name": "Honda Beat",
            "plate_number": "B 1234 ABC",
            "capacity": 1,
        }
        data.update(override)
        return data

    def test_list_only_returns_own_vehicles(self):
        Vehicle.objects.create(
            owner=self.user,
            vehicle_type="motor",
            name="Vario",
            plate_number="B 1111 AA",
            capacity=1,
        )
        response = self.client.get(reverse("api:vehicle-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["name"] for item in response.json()], ["Vario"])

    def test_create_vehicle_normalizes_plate_and_sets_owner(self):
        response = self.client.post(
            reverse("api:vehicle-list"),
            data=json.dumps(self.payload(plate_number="b 1234 abc")),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)

        vehicle = Vehicle.objects.get(name="Honda Beat")
        self.assertEqual(vehicle.owner, self.user)
        self.assertEqual(vehicle.plate_number, "B 1234 ABC")
        self.assertEqual(response.json()["capacity_display"], "1 kursi")

    def test_update_and_delete_own_vehicle(self):
        vehicle = Vehicle.objects.create(
            owner=self.user,
            vehicle_type="motor",
            name="Vario",
            plate_number="B 1111 AA",
            capacity=1,
        )
        detail_url = reverse("api:vehicle-detail", args=[vehicle.pk])

        response = self.client.patch(
            detail_url,
            data=json.dumps({"name": "Vario 160", "capacity": 2}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        vehicle.refresh_from_db()
        self.assertEqual(vehicle.name, "Vario 160")
        self.assertEqual(vehicle.capacity, 2)

        response = self.client.delete(detail_url)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Vehicle.objects.filter(pk=vehicle.pk).exists())

    def test_cannot_access_other_users_vehicle(self):
        vehicle = Vehicle.objects.get(owner=self.other)
        url = reverse("api:vehicle-detail", args=[vehicle.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(
            self.client.get(reverse("api:vehicle-list")).status_code,
            403,
        )


class RewardRedeemApiTest(TestCase):
    def setUp(self):
        self.user = make_user()
        self.user.add_reward_points(250, reason="Uji", reference="test:redeem")
        self.client.force_login(self.user)
        self.url = reverse("api:reward-redeem")

    def redeem(self, lots):
        return self.client.post(
            self.url,
            data=json.dumps({"lots": lots}),
            content_type="application/json",
        )

    def test_redeem_points_updates_balance_and_profile(self):
        response = self.redeem(2)
        self.assertEqual(response.status_code, 201)

        self.user.refresh_from_db()
        self.assertEqual(self.user.reward_points, 50)
        self.assertEqual(self.user.balance, 2 * RUPIAH_PER_EXCHANGE)
        self.assertEqual(
            Redemption.objects.get(user=self.user).status,
            Redemption.Status.APPROVED,
        )

        data = response.json()
        self.assertEqual(data["profile"]["reward_points"], 50)
        self.assertEqual(data["profile"]["balance"], 2 * RUPIAH_PER_EXCHANGE)
        self.assertEqual(data["profile"]["exchange_lots"], 0)
        self.assertEqual(data["profile"]["points_to_next"], 50)

    def test_redeem_too_many_points_is_rejected(self):
        response = self.redeem(3)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Poin kamu tidak cukup", response.json()["message"])

        self.user.refresh_from_db()
        self.assertEqual(self.user.reward_points, 250)
        self.assertEqual(self.user.balance, 0)
        self.assertEqual(Redemption.objects.count(), 0)

    def test_invalid_lots_is_rejected(self):
        response = self.redeem("abc")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Redemption.objects.count(), 0)

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.redeem(1).status_code, 403)
