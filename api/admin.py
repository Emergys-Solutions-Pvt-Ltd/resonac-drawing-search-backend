from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, PermissionItem, RolePermission, DrawingDocument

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
    list_filter = ('status', 'st')
    search_fields = ('document', 'title', 'sub1', 'sub2', 'file_name', 'user_name', 'keywords', 'manufacturer', 'discipline_code')
    ordering = ('-id',)
    raw_id_fields = ('user',)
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
    )

    def effective_user(self, obj):
        return obj.effective_user
    effective_user.short_description = 'User'

    def tags_preview(self, obj):
        if isinstance(obj.tags, list):
            return ", ".join(obj.tags)
        return ""
    tags_preview.short_description = 'Tags'


