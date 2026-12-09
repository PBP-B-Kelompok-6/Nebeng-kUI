from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from reservasi.models import Reservasi

from .models import RidePost
from .serializers import RidePostSerializer
from users.authentication import MobileSessionAuthentication

# Token dipakai aplikasi mobile; session tetap dipakai halaman web.
API_AUTH = [TokenAuthentication, MobileSessionAuthentication]

def _base_queryset(user):
    qs = RidePost.objects.select_related("author").annotate(
        pending_count=Count("reservations", filter=Q(reservations__status="MENUNGGU"))
    )
    if user.is_authenticated:
        qs = qs.prefetch_related(
            Prefetch(
                "reservations",
                queryset=Reservasi.objects.filter(penumpang=user),
                to_attr="my_res",
            )
        )
    return qs


@api_view(["GET", "HEAD", "POST"])
@authentication_classes(API_AUTH)
@permission_classes([IsAuthenticatedOrReadOnly])
def post_list(request):
    """GET: feed tebengan (publik). POST: buat post baru (wajib login)."""
    if request.method in ("GET", "HEAD"):
        user = request.user
        qs = _base_queryset(user)

        if request.query_params.get("mine") == "1":
            if not user.is_authenticated:
                raise NotAuthenticated("Login diperlukan untuk melihat postmu.")
            # Semua post milik sendiri, termasuk yang sudah penuh.
            qs = qs.filter(author=user)
        else:
            qs = qs.filter(
                status=RidePost.Status.AKTIF, departure_time__gte=timezone.now()
            )

        serializer = RidePostSerializer(
            qs.order_by("departure_time"), many=True, context={"request": request}
        )
        return Response(serializer.data)

    serializer = RidePostSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    # Penulis selalu diambil dari akun yang login, bukan dari body request.
    serializer.save(author=request.user)
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "HEAD", "DELETE"])
@authentication_classes(API_AUTH)
@permission_classes([IsAuthenticatedOrReadOnly])
def post_detail(request, pk):
    """GET: detail post (publik). DELETE: hanya pembuat post."""
    post = get_object_or_404(_base_queryset(request.user), pk=pk)

    if request.method == "DELETE":
        if post.author_id != request.user.id:
            raise PermissionDenied("Hanya pembuat post yang dapat menghapusnya.")
        post.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = RidePostSerializer(post, context={"request": request})
    return Response(serializer.data)