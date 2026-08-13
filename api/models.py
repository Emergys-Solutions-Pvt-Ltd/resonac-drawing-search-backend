from django.db import models
from django.contrib.auth.models import AbstractUser

class CustomUser(AbstractUser):
    ROLE_CHOICES = (
        ('Admin', 'Admin'),
        ('Engineer', 'Engineer'),
        ('Viewer', 'Viewer'),
    )
    STATUS_CHOICES = (
        ('Active', 'Active'),
        ('Inactive', 'Inactive'),
    )

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='Viewer')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Active')
    avatar_color = models.CharField(max_length=20, default='#3b82f6')
    last_active = models.CharField(max_length=100, default='Just now')

    def __str__(self):
        return f"{self.username} ({self.get_full_name() or self.email}) - {self.role}"


class PermissionItem(models.Model):
    key = models.CharField(max_length=50, unique=True, help_text="Unique permission key, e.g. search, view, download")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['key']

    def __str__(self):
        return f"{self.name} ({self.key})"


class RolePermission(models.Model):
    ROLE_CHOICES = (
        ('Admin', 'Admin'),
        ('Engineer', 'Engineer'),
        ('Viewer', 'Viewer'),
    )

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, unique=True)
    description = models.TextField(blank=True)
    permissions = models.ManyToManyField(PermissionItem, related_name='roles', blank=True)

    class Meta:
        ordering = ['role']

    def __str__(self):
        return f"Role: {self.role}"


class Building(models.Model):
    code = models.CharField(max_length=50, unique=True, help_text="Building code e.g. B-12, HQ-1")
    name = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return self.code


class Equipment(models.Model):
    code = models.CharField(max_length=50, unique=True, help_text="Equipment code e.g. EQ-044, EQ-201")
    name = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return self.code


class DrawingDocument(models.Model):
    STATUS_CHOICES = (
        ('Approved', 'Approved'),
        ('Draft', 'Draft'),
        ('Pending', 'Pending'),
        ('Archived', 'Archived'),
    )

    st = models.CharField(max_length=10, default='A')
    document = models.CharField(max_length=100, db_index=True)
    version = models.CharField(max_length=20, default='v1.0')
    
    user = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='documents')
    user_name = models.CharField(max_length=100, blank=True, help_text="Fallback author display name")
    
    building = models.ForeignKey(Building, on_delete=models.SET_NULL, null=True, blank=True, related_name='documents')
    building_code = models.CharField(max_length=50, blank=True, help_text="Fallback building code")
    
    drawing = models.CharField(max_length=100, default='N/A')
    title = models.CharField(max_length=255)
    sub1 = models.CharField(max_length=100, blank=True)
    sub2 = models.CharField(max_length=100, blank=True)
    
    equipment = models.ForeignKey(Equipment, on_delete=models.SET_NULL, null=True, blank=True, related_name='documents')
    equipment_code = models.CharField(max_length=50, blank=True, help_text="Fallback equipment code")
    
    manufacturer = models.CharField(max_length=100, blank=True, default='')
    discipline_code = models.CharField(max_length=50, blank=True, default='')
    cost_center = models.CharField(max_length=50, blank=True, default='')
    wbs = models.CharField(max_length=50, blank=True, default='')
    functional_location = models.CharField(max_length=100, blank=True, default='')
    keywords = models.CharField(max_length=500, blank=True, default='', help_text="Comma-separated keywords or tags for search")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Approved')
    last_modified = models.DateField(auto_now=True)
    file_name = models.CharField(max_length=255)
    document_file = models.FileField(upload_to='drawings/', null=True, blank=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f"{self.document} - {self.title} ({self.version})"

    @property
    def effective_user(self):
        if self.user:
            return self.user.username
        return self.user_name or "N/A"

    @property
    def effective_building(self):
        if self.building:
            return self.building.code
        return self.building_code or "N/A"

    @property
    def effective_equipment(self):
        if self.equipment:
            return self.equipment.code
        return self.equipment_code or "N/A"
