from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, PermissionItem, RolePermission, DrawingDocument, RepositorySource, IndexedFile, SapMetadata

@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ('id', 'username', 'email', 'first_name', 'last_name', 'role', 'status', 'last_active', 'is_staff')
    list_filter = ('role', 'status', 'is_staff', 'is_superuser', 'is_active')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    ordering = ('id',)

    fieldsets = UserAdmin.fieldsets + (
        ('Resonac Profile Info', {
            'fields': ('role', 'status', 'avatar_color', 'last_active'),
        }),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Resonac Profile Info', {
            'fields': ('role', 'status', 'avatar_color', 'last_active'),
        }),
    )


@admin.register(PermissionItem)
class PermissionItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'key', 'name', 'description')
    search_fields = ('key', 'name', 'description')
    ordering = ('key',)


@admin.register(RolePermission)
class RolePermissionAdmin(admin.ModelAdmin):
    list_display = ('id', 'role', 'description', 'get_permissions_count')
    filter_horizontal = ('permissions',)
    search_fields = ('role', 'description')

    def get_permissions_count(self, obj):
        return obj.permissions.count()
    get_permissions_count.short_description = 'Permissions Count'


@admin.register(DrawingDocument)
class DrawingDocumentAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'st', 'document', 'version', 'title', 
        'effective_user', 'status', 'tags_preview', 'last_modified', 'file_name'
    )
    list_editable = ('status', 'st')
    list_filter = ('status', 'st', 'origin', 'mapping_status')
    search_fields = ('document', 'title', 'revision', 'file_path', 'sub1', 'sub2', 'file_name', 'user_name', 'keywords', 'manufacturer', 'discipline_code')
    ordering = ('-id',)
    raw_id_fields = ('user', 'indexed_file', 'sap_metadata')
    fieldsets = (
        ('Document Identity', {
            'fields': ('st', 'document', 'version', 'title', 'status', 'file_name', 'document_file')
        }),
        ('Annotations & Tags', {
            'fields': ('annotations_kv', 'tags', 'keywords')
        }),
        ('Subtitles & Classifications', {
            'fields': ('sub1', 'sub2', 'manufacturer', 'discipline_code', 'cost_center', 'wbs', 'functional_location')
        }),
        ('Associations & Codes', {
            'fields': ('user', 'user_name', 'drawing')
        }),
        ('SAP Key & Revision', {
            'fields': ('revision', 'document_type', 'document_part', 'plant')
        }),
        ('Repository File', {
            'fields': ('origin', 'indexed_file', 'sap_metadata', 'mapping_status', 'file_path', 'file_size')
        }),
    )
    readonly_fields = ('origin', 'mapping_status', 'file_path', 'file_size')

    def effective_user(self, obj):
        return obj.effective_user
    effective_user.short_description = 'User'

    def tags_preview(self, obj):
        if isinstance(obj.tags, list):
            return ", ".join(obj.tags)
        return ""
    tags_preview.short_description = 'Tags'




@admin.action(description='Scan selected sources now (and refresh mapping)')
def scan_sources(modeladmin, request, queryset):
    from .services.indexing import scan_and_map
    summary = scan_and_map(queryset)
    for scan in summary['scans']:
        level = 'error' if scan['error'] else 'info'
        modeladmin.message_user(request, f"{scan['source']}: " + (scan['error'] or
            f"{scan['found']} files ({scan['created']} new, {scan['missing']} missing)"), level=level)


@admin.register(RepositorySource)
class RepositorySourceAdmin(admin.ModelAdmin):
    list_display = ('name', 'source_type', 'location', 'is_active', 'is_upload_target',
                    'last_scan_at', 'last_scan_status')
    list_filter = ('source_type', 'is_active', 'is_upload_target')
    search_fields = ('name', 'location')
    readonly_fields = ('last_scan_at', 'last_scan_status', 'last_scan_message', 'created_at')
    actions = [scan_sources]


@admin.register(IndexedFile)
class IndexedFileAdmin(admin.ModelAdmin):
    list_display = ('file_name', 'source', 'file_type', 'file_size', 'last_modified', 'parsed_number',
                    'mapping_status', 'is_duplicate', 'is_missing')
    list_filter = ('source', 'mapping_status', 'file_type', 'is_duplicate', 'is_missing')
    search_fields = ('file_name', 'relative_path', 'parsed_number')
    raw_id_fields = ('sap_metadata',)
    readonly_fields = ('first_seen', 'last_seen')


@admin.register(SapMetadata)
class SapMetadataAdmin(admin.ModelAdmin):
    list_display = ('document_number', 'document_type', 'document_part', 'document_version', 'description',
                    'revision', 'plant', 'mapping_status')
    list_filter = ('mapping_status', 'document_type', 'plant', 'import_batch')
    search_fields = ('document_number', 'description', 'equipment', 'material', 'file_name_hint')
