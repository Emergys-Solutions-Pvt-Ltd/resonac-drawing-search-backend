from rest_framework import serializers
from .models import CustomUser, PermissionItem, RolePermission, DrawingDocument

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


class DrawingDocumentSerializer(serializers.ModelSerializer):
    user = serializers.CharField(source='effective_user', required=False, allow_blank=True)
    building = serializers.SerializerMethodField()
    equipment = serializers.SerializerMethodField()
    disciplineCode = serializers.CharField(source='discipline_code', required=False, allow_blank=True)
    costCenter = serializers.CharField(source='cost_center', required=False, allow_blank=True)
    functionalLocation = serializers.CharField(source='functional_location', required=False, allow_blank=True)
    lastModified = serializers.DateField(source='last_modified', read_only=True)
    fileName = serializers.CharField(source='file_name', required=False, allow_blank=True)
    fileUrl = serializers.SerializerMethodField()
    annotationsKV = serializers.JSONField(source='annotations_kv', required=False)

    class Meta:
        model = DrawingDocument
        fields = [
            'id', 'st', 'document', 'version', 'user', 'building', 
            'drawing', 'title', 'sub1', 'sub2', 'equipment', 
            'manufacturer', 'discipline_code', 'disciplineCode', 
            'cost_center', 'costCenter', 'wbs', 'functional_location', 
            'functionalLocation', 'keywords', 'annotations_kv', 'annotationsKV',
            'tags', 'status', 'lastModified', 'fileName', 'fileUrl'
        ]

    def get_building(self, obj):
        if isinstance(obj.annotations_kv, dict):
            return obj.annotations_kv.get('building', 'N/A')
        return 'N/A'

    def get_equipment(self, obj):
        if isinstance(obj.annotations_kv, dict):
            return obj.annotations_kv.get('equipment', 'N/A')
        return 'N/A'

    def to_internal_value(self, data):
        data = data.copy()
        if 'disciplineCode' in data and 'discipline_code' not in data:
            data['discipline_code'] = data.pop('disciplineCode')
        if 'costCenter' in data and 'cost_center' not in data:
            data['cost_center'] = data.pop('costCenter')
        if 'functionalLocation' in data and 'functional_location' not in data:
            data['functional_location'] = data.pop('functionalLocation')
        if 'fileName' in data and 'file_name' not in data:
            data['file_name'] = data.pop('fileName')
        if 'annotationsKV' in data and 'annotations_kv' not in data:
            data['annotations_kv'] = data.pop('annotationsKV')

        # Handle building and equipment updates into annotations_kv if provided as direct fields
        building_input = data.pop('building', None)
        equipment_input = data.pop('equipment', None)
        if building_input or equipment_input:
            kv = data.get('annotations_kv') or {}
            if not isinstance(kv, dict):
                kv = {}
            if building_input:
                kv['building'] = building_input
            if equipment_input:
                kv['equipment'] = equipment_input
            data['annotations_kv'] = kv

        return super().to_internal_value(data)

    def get_fileUrl(self, obj):
        if obj.document_file:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.document_file.url)
            return obj.document_file.url
        return None

    def create(self, validated_data):
        user_val = validated_data.pop('effective_user', '')
        
        doc = DrawingDocument.objects.create(
            user_name=user_val,
            **validated_data
        )
        return doc

    def update(self, instance, validated_data):
        if 'effective_user' in validated_data:
            instance.user_name = validated_data.pop('effective_user')
            instance.user = CustomUser.objects.filter(username=instance.user_name).first()
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance



