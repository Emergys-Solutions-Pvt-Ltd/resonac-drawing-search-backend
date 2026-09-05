from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    CustomTokenObtainPairView,
    get_current_user,
    get_complete_mock_data,
    UserViewSet,
    PermissionItemViewSet,
    RolePermissionViewSet,
    DrawingDocumentViewSet
)

router = DefaultRouter()
router.register('documents', DrawingDocumentViewSet, basename='document')
router.register('users', UserViewSet, basename='user')
router.register('permissions', PermissionItemViewSet, basename='permission')
router.register('roles', RolePermissionViewSet, basename='role')

urlpatterns = [
    path('auth/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('auth/me/', get_current_user, name='get_current_user'),
    path('mock-data/', get_complete_mock_data, name='mock_data'),
    path('', include(router.urls)),
]

