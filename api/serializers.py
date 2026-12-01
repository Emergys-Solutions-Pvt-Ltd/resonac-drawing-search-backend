import json

from rest_framework import serializers
from .models import (
    CustomUser, PermissionItem, RolePermission, DrawingDocument,
    RepositorySource, IndexedFile, SapMetadata,
)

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

    # Repository / SAP metadata fields
    documentType = serializers.CharField(source='document_type', required=False, allow_blank=True)
    documentPart = serializers.CharField(source='document_part', required=False, allow_blank=True)
    mappingStatus = serializers.CharField(source='mapping_status', read_only=True)
    filePath = serializers.CharField(source='file_path', read_only=True)
    fileSize = serializers.IntegerField(source='file_size', read_only=True)
    source = serializers.SerializerMethodField()
    sourceType = serializers.SerializerMethodField()
    openUrl = serializers.SerializerMethodField()
    document_file = serializers.FileField(write_only=True, required=False, allow_null=True)

    class Meta:
        model = DrawingDocument
        fields = [
            'id', 'st', 'document', 'version', 'user', 'building',
            'drawing', 'title', 'sub1', 'sub2', 'equipment',
            'manufacturer', 'discipline_code', 'disciplineCode',
            'cost_center', 'costCenter', 'wbs', 'functional_location',
            'functionalLocation', 'keywords', 'annotations_kv', 'annotationsKV',
            'tags', 'status', 'lastModified', 'fileName', 'fileUrl',
            'revision', 'documentType', 'documentPart', 'plant', 'origin', 'mappingStatus',
            'filePath', 'fileSize', 'source', 'sourceType', 'openUrl', 'document_file',
        ]
        read_only_fields = ['origin']

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None:  # document addition: basic mandatory-field validation
            from django.conf import settings
            required = getattr(settings, 'DOCUMENT_REQUIRED_FIELDS', ['document', 'title'])
            missing = [f for f in required if not str(attrs.get(f, '') or '').strip()]
            if missing:
                raise serializers.ValidationError({f: 'This field is required.' for f in missing})
        return attrs

    def get_source(self, obj):
        return obj.indexed_file.source.name if obj.indexed_file_id else None

    def get_sourceType(self, obj):
        return obj.indexed_file.source.source_type if obj.indexed_file_id else None

    def get_openUrl(self, obj):
        """Where users open the original: cloud viewer link or the UNC/drive path of the share."""
        if obj.indexed_file_id:
            return obj.indexed_file.web_url or obj.file_path or None
        return None

    def get_building(self, obj):
        if isinstance(obj.annotations_kv, dict):
            return obj.annotations_kv.get('building', 'N/A')
        return 'N/A'

    def get_equipment(self, obj):
        if isinstance(obj.annotations_kv, dict):
            return obj.annotations_kv.get('equipment', 'N/A')
        return 'N/A'

    def to_internal_value(self, data):
        # Multipart uploads arrive as a QueryDict: flatten it (QueryDict.copy() would deep-copy the file)
        data = data.dict() if hasattr(data, 'dict') else data.copy()
        for json_key in ('annotationsKV', 'annotations_kv', 'tags'):
            if isinstance(data.get(json_key), str):
                try:
                    data[json_key] = json.loads(data[json_key]) if data[json_key].strip() else None
                except ValueError:
                    raise serializers.ValidationError({json_key: 'Must be valid JSON.'})
                if data[json_key] is None:
                    data.pop(json_key)
        if 'document_type' in data and 'documentType' not in data:
            data['documentType'] = data.pop('document_type')
        if 'document_part' in data and 'documentPart' not in data:
            data['documentPart'] = data.pop('document_part')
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
        if 'file' in data and 'document_file' not in data:
            data['document_file'] = data.pop('file')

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
        request = self.context.get('request')
        if obj.document_file:
            url = obj.document_file.url
        elif obj.indexed_file_id:
            # Streamed from the repository (share / OneDrive / Google Drive) through the API
            from django.urls import reverse
            url = reverse('document-file', kwargs={'pk': obj.pk})
        else:
            return None
        return request.build_absolute_uri(url) if request else url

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





class RepositorySourceSerializer(serializers.ModelSerializer):
    sourceTypeLabel = serializers.CharField(source='get_source_type_display', read_only=True)
    fileCount = serializers.SerializerMethodField()

    class Meta:
        model = RepositorySource
        fields = [
            'id', 'name', 'source_type', 'sourceTypeLabel', 'location', 'config', 'recursive',
            'allowed_extensions', 'is_active', 'is_upload_target', 'upload_subfolder',
            'last_scan_at', 'last_scan_status', 'last_scan_message', 'created_at', 'fileCount',
        ]
        read_only_fields = ['last_scan_at', 'last_scan_status', 'last_scan_message', 'created_at']

    def get_fileCount(self, obj):
        return obj.files.filter(is_missing=False).count()

    def validate_config(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('config must be a JSON object.')
        secret_keys = {'client_secret', 'password', 'private_key', 'secret'}
        found = secret_keys.intersection(k.lower() for k in value)
        if found:
            raise serializers.ValidationError(
                f'Do not store secrets ({", ".join(sorted(found))}) in config; use environment variables '
                f'(e.g. ONEDRIVE_CLIENT_SECRET or config "client_secret_env").')
        return value


class SapMetadataSerializer(serializers.ModelSerializer):
    fileCount = serializers.SerializerMethodField()

    class Meta:
        model = SapMetadata
        fields = [
            'id', 'document_number', 'document_type', 'document_part', 'document_version', 'description',
            'revision', 'plant', 'equipment', 'material', 'functional_location', 'discipline',
            'document_status', 'created_by', 'file_name_hint', 'extra', 'import_batch', 'imported_at',
            'mapping_status', 'fileCount',
        ]

    def get_fileCount(self, obj):
        return obj.files.filter(is_missing=False).count()


class IndexedFileSerializer(serializers.ModelSerializer):
    source = serializers.CharField(source='source.name', read_only=True)
    sourceType = serializers.CharField(source='source.source_type', read_only=True)
    displayPath = serializers.CharField(source='display_path', read_only=True)
    sapMetadata = SapMetadataSerializer(source='sap_metadata', read_only=True)
    documentId = serializers.SerializerMethodField()

    class Meta:
        model = IndexedFile
        fields = [
            'id', 'source', 'sourceType', 'file_name', 'relative_path', 'displayPath', 'file_type',
            'file_size', 'last_modified', 'web_url', 'parsed_number', 'parsed_type', 'parsed_part',
            'parsed_version', 'mapping_status', 'mapping_note', 'is_duplicate', 'is_missing',
            'first_seen', 'last_seen', 'sapMetadata', 'documentId',
        ]

    def get_documentId(self, obj):
        try:
            return obj.drawing_document.id
        except DrawingDocument.DoesNotExist:
            return None
