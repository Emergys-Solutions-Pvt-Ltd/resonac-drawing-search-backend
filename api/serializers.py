from rest_framework import serializers
from .models import CustomUser, PermissionItem, RolePermission, Building, Equipment, DrawingDocument

class UserSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()
    lastActive = serializers.CharField(source='last_active', required=False)
    avatarColor = serializers.CharField(source='avatar_color', required=False)

    class Meta:
        model = CustomUser
        fields = ['id', 'username', 'name', 'email', 'role', 'status', 'lastActive', 'avatarColor']

    def get_id(self, obj):
        return str(obj.id)

    def get_name(self, obj):
        return obj.get_full_name() or obj.username


class UserCreateUpdateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    name = serializers.CharField(write_only=True, required=False)
    avatarColor = serializers.CharField(write_only=True, required=False)
    lastActive = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = CustomUser
        fields = ['id', 'username', 'email', 'password', 'name', 'first_name', 'last_name', 'role', 'status', 'avatarColor', 'avatar_color', 'lastActive', 'last_active']

    def to_internal_value(self, data):
        data = data.copy()
        if 'avatarColor' in data and 'avatar_color' not in data:
            data['avatar_color'] = data.pop('avatarColor')
        if 'lastActive' in data and 'last_active' not in data:
            data['last_active'] = data.pop('lastActive')
        if 'name' in data and 'first_name' not in data:
            name_str = data.pop('name')
            if name_str:
                parts = name_str.strip().split(' ', 1)
                data['first_name'] = parts[0]
                if len(parts) > 1:
                    data['last_name'] = parts[1]
        if not data.get('username'):
            if data.get('email'):
                data['username'] = data['email'].split('@')[0]
            elif data.get('first_name'):
                data['username'] = data['first_name'].lower()
        return super().to_internal_value(data)

    def create(self, validated_data):
        password = validated_data.pop('password', None)
        user = CustomUser(**validated_data)
        if password:
            user.set_password(password)
        else:
            user.set_password("password123")
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance

    def to_representation(self, instance):
        return UserSerializer(instance).data


class PermissionItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PermissionItem
        fields = ['id', 'key', 'name', 'description']


class RolePermissionSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = RolePermission
        fields = ['role', 'description', 'permissions']

    def get_permissions(self, obj):
        return [perm.key for perm in obj.permissions.all()]


class BuildingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Building
        fields = ['id', 'code', 'name']


class EquipmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Equipment
        fields = ['id', 'code', 'name']


class DrawingDocumentSerializer(serializers.ModelSerializer):
    user = serializers.CharField(source='effective_user', required=False, allow_blank=True)
    building = serializers.CharField(source='effective_building', required=False, allow_blank=True)
    equipment = serializers.CharField(source='effective_equipment', required=False, allow_blank=True)
    disciplineCode = serializers.CharField(source='discipline_code', required=False, allow_blank=True)
    costCenter = serializers.CharField(source='cost_center', required=False, allow_blank=True)
    functionalLocation = serializers.CharField(source='functional_location', required=False, allow_blank=True)
    lastModified = serializers.DateField(source='last_modified', read_only=True)
    fileName = serializers.CharField(source='file_name')
    fileUrl = serializers.SerializerMethodField()

    class Meta:
        model = DrawingDocument
        fields = [
            'id', 'st', 'document', 'version', 'user', 'building', 
            'drawing', 'title', 'sub1', 'sub2', 'equipment', 
            'manufacturer', 'discipline_code', 'disciplineCode', 
            'cost_center', 'costCenter', 'wbs', 'functional_location', 
            'functionalLocation', 'keywords', 'status', 'lastModified', 'fileName', 'fileUrl'
        ]

    def get_fileUrl(self, obj):
        if obj.document_file:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.document_file.url)
            return obj.document_file.url
        return None

    def create(self, validated_data):
        user_val = validated_data.pop('effective_user', '')
        building_val = validated_data.pop('effective_building', '')
        equipment_val = validated_data.pop('effective_equipment', '')
        
        doc = DrawingDocument.objects.create(
            user_name=user_val,
            building_code=building_val,
            equipment_code=equipment_val,
            **validated_data
        )
        return doc

    def update(self, instance, validated_data):
        if 'effective_user' in validated_data:
            instance.user_name = validated_data.pop('effective_user')
        if 'effective_building' in validated_data:
            b_code = validated_data.pop('effective_building')
            instance.building_code = b_code
            instance.building = Building.objects.filter(code=b_code).first()
        if 'effective_equipment' in validated_data:
            e_code = validated_data.pop('effective_equipment')
            instance.equipment_code = e_code
            instance.equipment = Equipment.objects.filter(code=e_code).first()
        return super().update(instance, validated_data)

