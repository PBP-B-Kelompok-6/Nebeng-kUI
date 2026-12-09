from datetime import timedelta
from unittest import skipIf

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import RidePost

try:
    from rest_framework.authtoken.models import Token
except ImportError:  # authtoken belum terpasang di proyek
    Token = None

User = get_user_model()


def future(hours=24):
    return timezone.now() + timedelta(hours=hours)


class ForumApiTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.other = User.objects.create_user("other", password="pass12345")
        self.post = RidePost.objects.create(
            author=self.owner,
            pickup_point="Gerbang Kutek",
            destination="Fakultas Teknik",
            departure_time=future(),
            max_quota=2,
        )
        self.list_url = reverse("forum_api:post-list")
        self.detail_url = reverse("forum_api:post-detail", args=[self.post.pk])
        self.payload = {
            "pickup_point": "Stasiun UI",
            "destination": "Fasilkom",
            "departure_time": future(48).isoformat(),
            "max_quota": 3,
            "notes": "Motor, helm tersedia",
        }

    def as_user(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    # ------------------------------------------------------------- feed
    def test_feed_is_public_and_hides_full_and_past_posts(self):
        RidePost.objects.create(
            author=self.owner, pickup_point="A", destination="B",
            departure_time=future(), max_quota=1, filled_quota=1,
        )  # penuh
        RidePost.objects.create(
            author=self.owner, pickup_point="C", destination="D",
            departure_time=timezone.now() - timedelta(hours=1), max_quota=2,
        )  # sudah lewat
        response = self.as_user().get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([p["id"] for p in response.data], [self.post.pk])
        self.assertEqual(response.data[0]["seats_left"], 2)
        self.assertFalse(response.data[0]["is_mine"])

    def test_mine_requires_login(self):
        response = self.as_user().get(self.list_url, {"mine": "1"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_mine_includes_full_posts_and_only_own(self):
        full = RidePost.objects.create(
            author=self.owner, pickup_point="A", destination="B",
            departure_time=future(), max_quota=1, filled_quota=1,
        )
        RidePost.objects.create(
            author=self.other, pickup_point="X", destination="Y",
            departure_time=future(), max_quota=1,
        )
        response = self.as_user(self.owner).get(self.list_url, {"mine": "1"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {p["id"] for p in response.data}
        self.assertEqual(ids, {self.post.pk, full.pk})
        self.assertTrue(all(p["is_mine"] for p in response.data))

    # ----------------------------------------------------------- detail
    def test_detail_is_public(self):
        response = self.as_user().get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pickup_point"], "Gerbang Kutek")
        self.assertEqual(response.data["author"], "owner")

    def test_detail_not_found(self):
        url = reverse("forum_api:post-detail", args=[999999])
        self.assertEqual(self.as_user().get(url).status_code, status.HTTP_404_NOT_FOUND)

    # ----------------------------------------------------------- create
    def test_create_requires_login(self):
        count = RidePost.objects.count()
        response = self.as_user().post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(RidePost.objects.count(), count)

    def test_create_uses_request_user_as_author(self):
        body = dict(self.payload, author=self.owner.pk, filled_quota=3, status="penuh")
        response = self.as_user(self.other).post(self.list_url, body, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        created = RidePost.objects.get(pk=response.data["id"])
        self.assertEqual(created.author, self.other)
        self.assertEqual(created.filled_quota, 0)
        self.assertEqual(created.status, RidePost.Status.AKTIF)

    def test_create_invalid_input_returns_400_and_changes_nothing(self):
        count = RidePost.objects.count()
        cases = {
            "pickup_point": "<b></b>",
            "destination": "   ",
            "max_quota": 0,
            "departure_time": (timezone.now() - timedelta(hours=1)).isoformat(),
        }
        for field, value in cases.items():
            with self.subTest(field=field):
                body = dict(self.payload, **{field: value})
                response = self.as_user(self.owner).post(
                    self.list_url, body, format="json"
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)
        body = dict(self.payload, max_quota=7)
        response = self.as_user(self.owner).post(self.list_url, body, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(RidePost.objects.count(), count)

    def test_html_tags_are_stripped(self):
        body = dict(self.payload, pickup_point="<script>x</script>Halte", notes="<i>Hati-hati</i>")
        response = self.as_user(self.owner).post(self.list_url, body, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        saved = RidePost.objects.get(pk=response.data["id"])
        self.assertNotIn("<", saved.pickup_point)
        self.assertEqual(saved.notes, "Hati-hati")

    # ----------------------------------------------------------- delete
    def test_author_can_delete(self):
        response = self.as_user(self.owner).delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(RidePost.objects.filter(pk=self.post.pk).exists())

    def test_other_user_cannot_delete(self):
        response = self.as_user(self.other).delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(RidePost.objects.filter(pk=self.post.pk).exists())

    def test_visitor_cannot_delete(self):
        response = self.as_user().delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(RidePost.objects.filter(pk=self.post.pk).exists())

    # ------------------------------------------------------------ token
    @skipIf(Token is None, "rest_framework.authtoken tidak terpasang")
    def test_token_authentication(self):
        token = Token.objects.create(user=self.owner)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        response = client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        client.credentials(HTTP_AUTHORIZATION="Token palsu")
        response = client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    # ------------------------------------------------------------- CSRF
    def test_session_write_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username="owner", password="pass12345"))
        count = RidePost.objects.count()
        response = client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(RidePost.objects.count(), count)