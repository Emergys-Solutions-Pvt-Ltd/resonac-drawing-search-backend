import itertools
import mimetypes
import os

from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from .connectors import ConnectorError, get_connector
from .models import (
    CustomUser, DrawingDocument, IndexedFile, PermissionItem, RepositorySource, RolePermission, SapMetadata,
)
from .serializers import (
    UserSerializer,
    UserCreateUpdateSerializer,
    PermissionItemSerializer,
    RolePermissionSerializer,
    DrawingDocumentSerializer,
    IndexedFileSerializer,
    RepositorySourceSerializer,
    SapMetadataSerializer,
)
from .services.indexing import run_mapping, scan_and_map, sync_documents
from .services.reports import build_validation_workbook, validation_summary
from .services.sap_import import SapImportError, import_sap_metadata
from .services.uploads import UploadValidationError, store_in_repository, upload_target, validate_upload

class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data['user'] = UserSerializer(self.user).data
        return data

class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def get_current_user(request):
    serializer = UserSerializer(request.user)
    return Response(serializer.data)


class UserViewSet(viewsets.ModelViewSet):
    queryset = CustomUser.objects.all().order_by('id')
    
    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return UserCreateUpdateSerializer
        return UserSerializer


class PermissionItemViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = PermissionItem.objects.all()
    serializer_class = PermissionItemSerializer


class RolePermissionViewSet(viewsets.ModelViewSet):
    queryset = RolePermission.objects.all()
    serializer_class = RolePermissionSerializer
    lookup_field = 'role'

    @action(detail=True, methods=['post', 'put'])
    def set_permissions(self, request, role=None):
        role_perm = self.get_object()
        permission_keys = request.data.get('permissions', [])
        perms = PermissionItem.objects.filter(key__in=permission_keys)
        role_perm.permissions.set(perms)
        return Response(RolePermissionSerializer(role_perm).data)


class IsAdminRole(permissions.BasePermission):
    """Admin users (role 'Admin' or Django staff) only."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user.is_staff or getattr(user, 'role', '') == 'Admin'))


class OptionalPageNumberPagination(PageNumberPagination):
    """Paginates only when ?page or ?page_size is sent, so existing clients still get a plain list."""

    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 500

    def paginate_queryset(self, queryset, request, view=None):
        if 'page' not in request.query_params and 'page_size' not in request.query_params:
            return None
        return super().paginate_queryset(queryset, request, view)


DOCUMENT_ORDERING_FIELDS = [
    'id', 'document', 'title', 'version', 'revision', 'drawing', 'status', 'last_modified', 'file_name',
    'file_size', 'discipline_code', 'plant', 'document_type', 'mapping_status', 'origin',
]


class DrawingDocumentViewSet(viewsets.ModelViewSet):
    queryset = DrawingDocument.objects.select_related('indexed_file__source', 'user')
    serializer_class = DrawingDocumentSerializer
    pagination_class = OptionalPageNumberPagination
    filter_backends = [filters.OrderingFilter]
    ordering_fields = DOCUMENT_ORDERING_FIELDS
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def _save_with_file(self, serializer, **extra):
        """Document addition: put an uploaded file into the agreed repository folder."""
        upload = serializer.validated_data.get('document_file')
        if not upload:
            serializer.validated_data.pop('document_file', None)
            return serializer.save(**extra)
        try:
            validate_upload(upload)
        except UploadValidationError as exc:
            raise ValidationError({'document_file': str(exc)})
        if not serializer.validated_data.get('file_name'):
            extra['file_name'] = upload.name

        target = upload_target()
        if target is None:  # no repository configured -> keep the previous behaviour (MEDIA_ROOT)
            return serializer.save(**extra)

        serializer.validated_data.pop('document_file')
        with transaction.atomic():
            doc = serializer.save(**extra)
            try:
                store_in_repository(doc, upload, target)
            except ConnectorError as exc:
                transaction.set_rollback(True)
                raise APIException(f'Could not store the file in repository "{target.name}": {exc}', code=502)
        return doc

    def perform_create(self, serializer):
        upload = serializer.validated_data.get('document_file')
        self._save_with_file(serializer, origin='Upload' if upload else 'Manual')

    def perform_update(self, serializer):
        self._save_with_file(serializer)

    @action(detail=True, methods=['get'], url_path='file', url_name='file')
    def file(self, request, pk=None):
        """Stream the original file from its repository (share, OneDrive or Google Drive)."""
        doc = self.get_object()
        disposition = 'attachment' if request.query_params.get('download') in ('1', 'true') else 'inline'
        if doc.document_file:
            return FileResponse(doc.document_file.open('rb'), as_attachment=disposition == 'attachment',
                                filename=doc.file_name or os.path.basename(doc.document_file.name))
        indexed = doc.indexed_file
        if indexed is None:
            raise NotFound('This document has no file attached.')
        try:
            stream = iter(get_connector(indexed.source).iter_content(indexed.external_id))
            first = next(stream, b'')  # surface connection errors before the response starts
        except ConnectorError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        content_type = mimetypes.guess_type(indexed.file_name)[0] or 'application/octet-stream'
        response = StreamingHttpResponse(itertools.chain([first], stream), content_type=content_type)
        response['Content-Disposition'] = content_disposition_header(disposition == 'attachment', indexed.file_name)
        if indexed.file_size:
            response['Content-Length'] = str(indexed.file_size)
        return response

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params

        search_query = params.get('search', None) or params.get('q', None)
        manufacturer = params.get('manufacturer', None)
        author = params.get('author', None) or params.get('user', None)
        drawing_number = params.get('drawing_number', None) or params.get('drawingNumber', None) or params.get('drawing', None)
        discipline_code = params.get('discipline_code', None) or params.get('disciplineCode', None) or params.get('discipline', None)
        sub1 = params.get('sub1', None)
        sub2 = params.get('sub2', None)
        cost_center = params.get('cost_center', None) or params.get('costCenter', None)
        wbs = params.get('wbs', None)
        building = params.get('building_number', None) or params.get('buildingNumber', None) or params.get('building', None)
        title = params.get('title', None)
        functional_location = params.get('functional_location', None) or params.get('functionalLocation', None)
        equipment = params.get('equipment_number', None) or params.get('equipmentNumber', None) or params.get('equipment', None)
        tag_filter = params.get('tag', None) or params.get('tags', None)
        status_filter = params.get('status', None)
        format_filter = params.get('format', None)
        revision = params.get('revision', None)
        document_type = params.get('document_type', None) or params.get('documentType', None)
        plant = params.get('plant', None)
        mapping_status = params.get('mapping_status', None) or params.get('mappingStatus', None)
        source_filter = params.get('source', None)
        origin = params.get('origin', None)

        if revision:
            qs = qs.filter(revision__icontains=revision)
        if document_type:
            qs = qs.filter(document_type__iexact=document_type)
        if plant and plant != 'All':
            qs = qs.filter(plant__icontains=plant)
        if mapping_status and mapping_status != 'All':
            qs = qs.filter(mapping_status=mapping_status)
        if source_filter and source_filter != 'All':
            if source_filter.isdigit():
                qs = qs.filter(indexed_file__source_id=int(source_filter))
            else:
                qs = qs.filter(indexed_file__source__name=source_filter)
        if origin and origin != 'All':
            qs = qs.filter(origin=origin)

        if search_query:
            sq = search_query.strip()
            if sq.startswith('*') and sq.endswith('*') and len(sq) > 2:
                pattern = sq[1:-1]
                q_filter = (
                    Q(title__icontains=pattern) | Q(document__icontains=pattern) | Q(drawing__icontains=pattern) |
                    Q(user_name__icontains=pattern) | Q(user__username__icontains=pattern) | Q(sub1__icontains=pattern) |
                    Q(sub2__icontains=pattern) | Q(manufacturer__icontains=pattern) | Q(discipline_code__icontains=pattern) |
                    Q(cost_center__icontains=pattern) | Q(wbs__icontains=pattern) | Q(functional_location__icontains=pattern) |
                    Q(keywords__icontains=pattern) | Q(file_name__icontains=pattern) | Q(tags__icontains=pattern) | Q(annotations_kv__icontains=pattern) |
                    Q(revision__icontains=pattern) | Q(plant__icontains=pattern) | Q(file_path__icontains=pattern)
                )
            elif sq.startswith('*') and len(sq) > 1:
                pattern = sq[1:]
                q_filter = (
                    Q(title__iendswith=pattern) | Q(document__iendswith=pattern) | Q(drawing__iendswith=pattern) |
                    Q(user_name__iendswith=pattern) | Q(user__username__iendswith=pattern) | Q(sub1__iendswith=pattern) |
                    Q(sub2__iendswith=pattern) | Q(manufacturer__iendswith=pattern) | Q(discipline_code__iendswith=pattern) |
                    Q(keywords__icontains=pattern) | Q(file_name__iendswith=pattern) | Q(tags__icontains=pattern) | Q(annotations_kv__icontains=pattern)
                )
            elif sq.endswith('*') and len(sq) > 1:
                pattern = sq[:-1]
                q_filter = (
                    Q(title__istartswith=pattern) | Q(document__istartswith=pattern) | Q(drawing__istartswith=pattern) |
                    Q(user_name__istartswith=pattern) | Q(user__username__istartswith=pattern) | Q(sub1__istartswith=pattern) |
                    Q(sub2__istartswith=pattern) | Q(manufacturer__istartswith=pattern) | Q(discipline_code__istartswith=pattern) |
                    Q(keywords__icontains=pattern) | Q(file_name__istartswith=pattern) | Q(tags__icontains=pattern) | Q(annotations_kv__icontains=pattern)
                )
            else:
                q_filter = (
                    Q(title__icontains=sq) | Q(document__icontains=sq) | Q(drawing__icontains=sq) |
                    Q(user_name__icontains=sq) | Q(user__username__icontains=sq) | Q(sub1__icontains=sq) |
                    Q(sub2__icontains=sq) | Q(manufacturer__icontains=sq) | Q(discipline_code__icontains=sq) |
                    Q(cost_center__icontains=sq) | Q(wbs__icontains=sq) | Q(functional_location__icontains=sq) |
                    Q(keywords__icontains=sq) | Q(file_name__icontains=sq) | Q(tags__icontains=sq) | Q(annotations_kv__icontains=sq) |
                    Q(revision__icontains=sq) | Q(plant__icontains=sq) | Q(file_path__icontains=sq)
                )
            qs = qs.filter(q_filter)

        if manufacturer:
            qs = qs.filter(manufacturer__icontains=manufacturer)

        if author:
            qs = qs.filter(Q(user_name__icontains=author) | Q(user__username__icontains=author) | Q(user__first_name__icontains=author) | Q(user__last_name__icontains=author))

        if drawing_number:
            qs = qs.filter(Q(drawing__icontains=drawing_number) | Q(document__icontains=drawing_number))

        if discipline_code:
            qs = qs.filter(discipline_code__icontains=discipline_code)

        if sub1:
            qs = qs.filter(sub1__icontains=sub1)

        if sub2:
            qs = qs.filter(sub2__icontains=sub2)

        if cost_center:
            qs = qs.filter(cost_center__icontains=cost_center)

        if wbs:
            qs = qs.filter(wbs__icontains=wbs)

        if building and building != 'All':
            qs = qs.filter(annotations_kv__icontains=building)

        if title:
            qs = qs.filter(title__icontains=title)

        if functional_location:
            qs = qs.filter(functional_location__icontains=functional_location)

        if equipment and equipment != 'All':
            qs = qs.filter(annotations_kv__icontains=equipment)

        if tag_filter:
            qs = qs.filter(tags__icontains=tag_filter)

        if status_filter and status_filter != 'All':
            qs = qs.filter(status=status_filter)

        if format_filter and format_filter != 'All':
            fmt = format_filter.lower()
            qs = qs.filter(file_name__icontains=fmt)

        return qs


@api_view(['GET'])
def get_complete_mock_data(request):
    """
    Returns the complete bundle matching the MockData structure expected by the frontend:
    {
       files: [...],
       users: [...],
       permissions: [...],
       rolePermissions: { Admin: [...], Engineer: [...], Viewer: [...] },
       roleDescriptions: { Admin: "...", Engineer: "...", Viewer: "..." }
    }
    """
    files = DrawingDocumentSerializer(DrawingDocument.objects.all(), many=True, context={'request': request}).data
    users = UserSerializer(CustomUser.objects.all(), many=True).data
    permissions = PermissionItemSerializer(PermissionItem.objects.all(), many=True).data
    
    role_perms_qs = RolePermission.objects.all()
    role_permissions_dict = {}
    role_descriptions_dict = {}

    for rp in role_perms_qs:
        role_permissions_dict[rp.role] = [p.key for p in rp.permissions.all()]
        role_descriptions_dict[rp.role] = rp.description

    # Defaults if database doesn't have roles yet
    default_roles = ['Admin', 'Engineer', 'Viewer']
    for r in default_roles:
        if r not in role_permissions_dict:
            role_permissions_dict[r] = []
        if r not in role_descriptions_dict:
            role_descriptions_dict[r] = f"{r} role access."

    return Response({
        'files': files,
        'users': users,
        'permissions': permissions,
        'rolePermissions': role_permissions_dict,
        'roleDescriptions': role_descriptions_dict,
    })



# ---------------------------------------------------------------------------
# Repository sources (network share / shared OneDrive / shared Google Drive)
# ---------------------------------------------------------------------------
class RepositorySourceViewSet(viewsets.ModelViewSet):
    """Admin management of the folders the application reads drawings from."""

    queryset = RepositorySource.objects.all()
    serializer_class = RepositorySourceSerializer
    permission_classes = [IsAdminRole]

    @action(detail=True, methods=['post'], url_path='test-connection')
    def test_connection(self, request, pk=None):
        source = self.get_object()
        try:
            return Response(get_connector(source).test_connection())
        except ConnectorError as exc:
            return Response({'ok': False, 'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def scan(self, request, pk=None):
        """Scan this folder now, then refresh metadata mapping and search records.

        Large repositories should be scanned with ``python manage.py scan_repository`` (scheduled task).
        """
        source = self.get_object()
        do_mapping = str(request.data.get('map', 'true')).lower() not in ('false', '0', 'no')
        summary = scan_and_map([source], do_mapping=do_mapping)
        scan = summary['scans'][0]
        code = status.HTTP_502_BAD_GATEWAY if scan['error'] else status.HTTP_200_OK
        return Response(summary, status=code)

    @action(detail=False, methods=['post'], url_path='scan-all')
    def scan_all(self, request):
        return Response(scan_and_map())


class IndexedFileViewSet(viewsets.ReadOnlyModelViewSet):
    """Files discovered in the repositories with their SAP mapping status."""

    serializer_class = IndexedFileSerializer
    permission_classes = [IsAdminRole]
    pagination_class = OptionalPageNumberPagination
    filter_backends = [filters.OrderingFilter, filters.SearchFilter]
    ordering_fields = ['file_name', 'relative_path', 'file_size', 'last_modified', 'mapping_status', 'file_type']
    search_fields = ['file_name', 'relative_path', 'parsed_number']

    def get_queryset(self):
        qs = IndexedFile.objects.select_related('source', 'sap_metadata')
        p = self.request.query_params
        if p.get('source'):
            qs = qs.filter(source_id=p['source']) if p['source'].isdigit() else qs.filter(source__name=p['source'])
        if p.get('mapping_status'):
            qs = qs.filter(mapping_status=p['mapping_status'])
        if p.get('file_type'):
            qs = qs.filter(file_type=p['file_type'].lower().lstrip('.'))
        if p.get('duplicates') in ('1', 'true'):
            qs = qs.filter(is_duplicate=True)
        if p.get('missing') in ('1', 'true'):
            qs = qs.filter(is_missing=True)
        elif p.get('missing') not in ('all',):
            qs = qs.filter(is_missing=False)
        return qs


class SapMetadataViewSet(viewsets.ReadOnlyModelViewSet):
    """SAP metadata imported from the ECC Excel/CSV extract."""

    serializer_class = SapMetadataSerializer
    permission_classes = [IsAdminRole]
    pagination_class = OptionalPageNumberPagination
    filter_backends = [filters.OrderingFilter, filters.SearchFilter]
    ordering_fields = ['document_number', 'document_type', 'document_version', 'mapping_status', 'imported_at']
    search_fields = ['document_number', 'description', 'equipment', 'material', 'plant']

    def get_queryset(self):
        qs = SapMetadata.objects.all()
        if self.request.query_params.get('mapping_status'):
            qs = qs.filter(mapping_status=self.request.query_params['mapping_status'])
        return qs

    @action(detail=False, methods=['post'], url_path='import', parser_classes=[MultiPartParser, FormParser])
    def import_file(self, request):
        """Upload the SAP Excel/CSV extract (multipart field "file"); mapping is refreshed afterwards."""
        upload = request.FILES.get('file')
        if not upload:
            return Response({'detail': 'Send the Excel/CSV extract in the "file" field.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            result = import_sap_metadata(upload, file_name=upload.name, sheet=request.data.get('sheet') or None)
        except SapImportError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if str(request.data.get('map', 'true')).lower() not in ('false', '0', 'no'):
            result['mapping'] = run_mapping()
            result['documents'] = sync_documents()
        return Response(result, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def validation_summary_view(request):
    return Response(validation_summary())


@api_view(['GET'])
@permission_classes([IsAdminRole])
def validation_report_view(request):
    """Excel validation / mapping report for Resonac review (Part 1 output)."""
    data = build_validation_workbook().getvalue()
    response = HttpResponse(
        data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = content_disposition_header(
        True, f'drawing_metadata_validation_{timezone.now():%Y%m%d_%H%M}.xlsx')
    return response


@api_view(['POST'])
@permission_classes([IsAdminRole])
def run_mapping_view(request):
    result = run_mapping()
    result['documents'] = sync_documents()
    return Response(result)
