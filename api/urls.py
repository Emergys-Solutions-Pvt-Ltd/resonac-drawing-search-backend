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
    DrawingDocumentViewSet,
    RepositorySourceViewSet,
    IndexedFileViewSet,
    SapMetadataViewSet,
    validation_summary_view,
    validation_report_view,
    run_mapping_view,
)

router = DefaultRouter()
router.register('documents', DrawingDocumentViewSet, basename='document')
router.register('users', UserViewSet, basename='user')
router.register('permissions', PermissionItemViewSet, basename='permission')
router.register('roles', RolePermissionViewSet, basename='role')
router.register('sources', RepositorySourceViewSet, basename='source')
router.register('indexed-files', IndexedFileViewSet, basename='indexed-file')
router.register('sap-metadata', SapMetadataViewSet, basename='sap-metadata')

urlpatterns = [
    path('auth/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('auth/me/', get_current_user, name='get_current_user'),
    path('mock-data/', get_complete_mock_data, name='mock_data'),
    path('validation/summary/', validation_summary_view, name='validation_summary'),
    path('validation/report/', validation_report_view, name='validation_report'),
    path('validation/run-mapping/', run_mapping_view, name='validation_run_mapping'),
    path('', include(router.urls)),
]
