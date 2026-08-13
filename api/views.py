from rest_framework import viewsets, status, permissions
from rest_framework.decorators import api_view, permission_classes, action
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django.db.models import Q

from .models import CustomUser, PermissionItem, RolePermission, Building, Equipment, DrawingDocument
from .serializers import (
    UserSerializer, 
    UserCreateUpdateSerializer,
    PermissionItemSerializer, 
    RolePermissionSerializer,
    BuildingSerializer, 
    EquipmentSerializer, 
    DrawingDocumentSerializer
)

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


class BuildingViewSet(viewsets.ModelViewSet):
    queryset = Building.objects.all()
    serializer_class = BuildingSerializer


class EquipmentViewSet(viewsets.ModelViewSet):
    queryset = Equipment.objects.all()
    serializer_class = EquipmentSerializer


class DrawingDocumentViewSet(viewsets.ModelViewSet):
    queryset = DrawingDocument.objects.all()
    serializer_class = DrawingDocumentSerializer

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
        status_filter = params.get('status', None)
        format_filter = params.get('format', None)

        if search_query:
            sq = search_query.strip()
            if sq.startswith('*') and sq.endswith('*') and len(sq) > 2:
                pattern = sq[1:-1]
                q_filter = (
                    Q(title__icontains=pattern) | Q(document__icontains=pattern) | Q(drawing__icontains=pattern) |
                    Q(user_name__icontains=pattern) | Q(user__username__icontains=pattern) | Q(sub1__icontains=pattern) |
                    Q(sub2__icontains=pattern) | Q(manufacturer__icontains=pattern) | Q(discipline_code__icontains=pattern) |
                    Q(cost_center__icontains=pattern) | Q(wbs__icontains=pattern) | Q(functional_location__icontains=pattern) |
                    Q(keywords__icontains=pattern) | Q(file_name__icontains=pattern)
                )
            elif sq.startswith('*') and len(sq) > 1:
                pattern = sq[1:]
                q_filter = (
                    Q(title__iendswith=pattern) | Q(document__iendswith=pattern) | Q(drawing__iendswith=pattern) |
                    Q(user_name__iendswith=pattern) | Q(user__username__iendswith=pattern) | Q(sub1__iendswith=pattern) |
                    Q(sub2__iendswith=pattern) | Q(manufacturer__iendswith=pattern) | Q(discipline_code__iendswith=pattern) |
                    Q(keywords__icontains=pattern) | Q(file_name__iendswith=pattern)
                )
            elif sq.endswith('*') and len(sq) > 1:
                pattern = sq[:-1]
                q_filter = (
                    Q(title__istartswith=pattern) | Q(document__istartswith=pattern) | Q(drawing__istartswith=pattern) |
                    Q(user_name__istartswith=pattern) | Q(user__username__istartswith=pattern) | Q(sub1__istartswith=pattern) |
                    Q(sub2__istartswith=pattern) | Q(manufacturer__istartswith=pattern) | Q(discipline_code__istartswith=pattern) |
                    Q(keywords__icontains=pattern) | Q(file_name__istartswith=pattern)
                )
            else:
                q_filter = (
                    Q(title__icontains=sq) | Q(document__icontains=sq) | Q(drawing__icontains=sq) |
                    Q(user_name__icontains=sq) | Q(user__username__icontains=sq) | Q(sub1__icontains=sq) |
                    Q(sub2__icontains=sq) | Q(manufacturer__icontains=sq) | Q(discipline_code__icontains=sq) |
                    Q(cost_center__icontains=sq) | Q(wbs__icontains=sq) | Q(functional_location__icontains=sq) |
                    Q(keywords__icontains=sq) | Q(file_name__icontains=sq)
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
            qs = qs.filter(Q(building__code__icontains=building) | Q(building_code__icontains=building))

        if title:
            qs = qs.filter(title__icontains=title)

        if functional_location:
            qs = qs.filter(functional_location__icontains=functional_location)

        if equipment and equipment != 'All':
            qs = qs.filter(Q(equipment__code__icontains=equipment) | Q(equipment_code__icontains=equipment))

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
