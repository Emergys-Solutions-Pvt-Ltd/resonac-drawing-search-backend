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



def normalize_document_number(value) -> str:
    """Normalise a document number for matching (SAP DOKNR is zero padded to 25 chars)."""
    text = str(value or '').strip().upper()
    if text.isdigit():
        text = text.lstrip('0') or '0'
    return text


class RepositorySource(models.Model):
    """A folder that holds drawings: network share, shared OneDrive or shared Google Drive."""

    TYPE_LOCAL = 'local'
    TYPE_ONEDRIVE = 'onedrive'
    TYPE_GDRIVE = 'gdrive'
    SOURCE_TYPES = (
        (TYPE_LOCAL, 'Local folder / Network share (UNC, mapped drive)'),
        (TYPE_ONEDRIVE, 'OneDrive / SharePoint shared folder'),
        (TYPE_GDRIVE, 'Google Drive shared folder'),
    )

    name = models.CharField(max_length=100, unique=True)
    source_type = models.CharField(max_length=20, choices=SOURCE_TYPES, default=TYPE_LOCAL)
    location = models.CharField(
        max_length=1000,
        help_text=r'Folder path (e.g. \\server\share\Drawings or Z:\Drawings), OneDrive/SharePoint '
                  'sharing link, or Google Drive folder link / ID.')
    config = models.JSONField(
        default=dict, blank=True,
        help_text='Non-secret connector options, e.g. {"drive_id": "..."} or {"user": "upn"} for OneDrive, '
                  '{"impersonate_user": "..."} for Google Drive. Secrets belong in environment variables.')
    recursive = models.BooleanField(default=True, help_text='Include sub folders when scanning.')
    allowed_extensions = models.CharField(
        max_length=200, blank=True, default='',
        help_text='Comma separated, e.g. "dwg,pdf,tif,tiff,txt". Blank = system default.')
    is_active = models.BooleanField(default=True)
    is_upload_target = models.BooleanField(
        default=False, help_text='Newly added documents are stored in this repository.')
    upload_subfolder = models.CharField(max_length=255, blank=True, default='',
                                        help_text='Sub folder for uploaded documents, e.g. "Uploads".')

    last_scan_at = models.DateTimeField(null=True, blank=True)
    last_scan_status = models.CharField(max_length=20, blank=True, default='')
    last_scan_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.get_source_type_display()})"

    def extension_list(self):
        return [e.strip().lower().lstrip('.') for e in self.allowed_extensions.split(',') if e.strip()]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_upload_target:  # only one upload target at a time
            RepositorySource.objects.exclude(pk=self.pk).filter(is_upload_target=True).update(is_upload_target=False)


class SapMetadata(models.Model):
    """One document-info-record row from the SAP ECC Excel/CSV extract."""

    STATUS_NO_FILE = 'No File'
    STATUS_MATCHED = 'Matched'
    STATUS_DUPLICATE = 'Duplicate Files'

    document_number = models.CharField(max_length=100, help_text='SAP DOKNR')
    normalized_number = models.CharField(max_length=100, db_index=True, editable=False)
    document_type = models.CharField(max_length=20, blank=True, default='', help_text='SAP DOKAR')
    document_part = models.CharField(max_length=20, blank=True, default='', help_text='SAP DOKTL')
    document_version = models.CharField(max_length=20, blank=True, default='', help_text='SAP DOKVR')
    description = models.CharField(max_length=500, blank=True, default='')
    revision = models.CharField(max_length=50, blank=True, default='')
    plant = models.CharField(max_length=50, blank=True, default='')
    equipment = models.CharField(max_length=100, blank=True, default='')
    material = models.CharField(max_length=100, blank=True, default='')
    functional_location = models.CharField(max_length=100, blank=True, default='')
    discipline = models.CharField(max_length=100, blank=True, default='')
    document_status = models.CharField(max_length=50, blank=True, default='')
    created_by = models.CharField(max_length=100, blank=True, default='')
    file_name_hint = models.CharField(max_length=255, blank=True, default='',
                                      help_text='Original file name from the extract, when provided.')
    extra = models.JSONField(default=dict, blank=True, help_text='Other columns from the SAP extract.')

    import_batch = models.CharField(max_length=100, blank=True, default='')
    imported_at = models.DateTimeField(auto_now=True)
    mapping_status = models.CharField(max_length=20, default=STATUS_NO_FILE, db_index=True)

    class Meta:
        ordering = ['document_number', 'document_type', 'document_part', 'document_version']
        unique_together = ('document_number', 'document_type', 'document_part', 'document_version')
        verbose_name = 'SAP metadata'
        verbose_name_plural = 'SAP metadata'

    def save(self, *args, **kwargs):
        self.normalized_number = normalize_document_number(self.document_number)
        super().save(*args, **kwargs)

    def __str__(self):
        key = '/'.join(x for x in (self.document_type, self.document_part, self.document_version) if x)
        return f"{self.document_number} {key}".strip()


class IndexedFile(models.Model):
    """A file found in a repository source during a scan (the file itself stays in the repository)."""

    STATUS_MATCHED = 'Matched'
    STATUS_PARTIAL = 'Partial'
    STATUS_AMBIGUOUS = 'Ambiguous'
    STATUS_UNMATCHED = 'Unmatched'
    STATUS_MANUAL = 'Manual'
    MAPPING_CHOICES = (
        (STATUS_MATCHED, 'Matched'),
        (STATUS_PARTIAL, 'Partial (document number only)'),
        (STATUS_AMBIGUOUS, 'Ambiguous (several SAP records)'),
        (STATUS_UNMATCHED, 'Unmatched'),
        (STATUS_MANUAL, 'Manual metadata (uploaded)'),
    )

    source = models.ForeignKey(RepositorySource, on_delete=models.CASCADE, related_name='files')
    external_id = models.CharField(max_length=500, help_text='Path (local) or item ID (cloud).')
    file_name = models.CharField(max_length=255, db_index=True)
    relative_path = models.CharField(max_length=1000)
    file_type = models.CharField(max_length=20, blank=True, default='', db_index=True)
    file_size = models.BigIntegerField(default=0)
    last_modified = models.DateTimeField(null=True, blank=True)
    web_url = models.CharField(max_length=1000, blank=True, default='')

    parsed_number = models.CharField(max_length=100, blank=True, default='', db_index=True)
    parsed_type = models.CharField(max_length=20, blank=True, default='')
    parsed_part = models.CharField(max_length=20, blank=True, default='')
    parsed_version = models.CharField(max_length=20, blank=True, default='')

    sap_metadata = models.ForeignKey(SapMetadata, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='files')
    mapping_status = models.CharField(max_length=20, choices=MAPPING_CHOICES, default=STATUS_UNMATCHED,
                                      db_index=True)
    mapping_note = models.CharField(max_length=255, blank=True, default='')
    is_duplicate = models.BooleanField(default=False)
    is_missing = models.BooleanField(default=False, help_text='Not found during the last scan.')
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['relative_path']
        unique_together = ('source', 'external_id')

    def __str__(self):
        return f"{self.source.name}: {self.relative_path}"

    @property
    def display_path(self):
        """Full path users can open directly (UNC / drive path for local shares)."""
        if self.source.source_type == RepositorySource.TYPE_LOCAL:
            base = self.source.location.rstrip('\\/')
            sep = '\\' if ('\\' in base or ':' in base[:3]) else '/'
            return base + sep + self.relative_path.replace('/', sep)
        return self.web_url or self.relative_path


class DrawingDocument(models.Model):
    STATUS_CHOICES = (
        ('Approved', 'Approved'),
        ('Draft', 'Draft'),
        ('Pending', 'Pending'),
        ('Archived', 'Archived'),
    )
    ORIGIN_CHOICES = (
        ('Manual', 'Manual entry'),
        ('Repository', 'Repository scan'),
        ('Upload', 'Document addition'),
    )

    st = models.CharField(max_length=10, default='A')
    document = models.CharField(max_length=100, db_index=True)
    version = models.CharField(max_length=20, default='v1.0')
    
    user = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='documents')
    user_name = models.CharField(max_length=100, blank=True, help_text="Fallback author display name")
        
    drawing = models.CharField(max_length=100, default='N/A')
    title = models.CharField(max_length=255)
    sub1 = models.CharField(max_length=100, blank=True)
    sub2 = models.CharField(max_length=100, blank=True)
        
    manufacturer = models.CharField(max_length=100, blank=True, default='')
    discipline_code = models.CharField(max_length=50, blank=True, default='')
    cost_center = models.CharField(max_length=50, blank=True, default='')
    wbs = models.CharField(max_length=50, blank=True, default='')
    functional_location = models.CharField(max_length=100, blank=True, default='')
    keywords = models.CharField(max_length=500, blank=True, default='', help_text="Comma-separated keywords or tags for search")

    # Annotations
    annotations_kv = models.JSONField(default=dict, blank=True, help_text="Key-Value annotations e.g. {'building': 'B-12', 'equipment': 'EQ-044'}")
    tags = models.JSONField(default=list, blank=True, help_text="Tag annotations e.g. ['block_c', 'step_control', 'Pressure Main Connection']")

    # SAP document-info-record key & revision (scope: revision number kept as metadata only)
    revision = models.CharField(max_length=50, blank=True, default='', db_index=True)
    document_type = models.CharField(max_length=20, blank=True, default='')
    document_part = models.CharField(max_length=20, blank=True, default='')
    plant = models.CharField(max_length=50, blank=True, default='')

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Approved')
    last_modified = models.DateField(auto_now=True)
    file_name = models.CharField(max_length=255)
    document_file = models.FileField(upload_to='drawings/', null=True, blank=True)

    # Link to the file in its repository (network share / OneDrive / Google Drive)
    origin = models.CharField(max_length=20, choices=ORIGIN_CHOICES, default='Manual')
    indexed_file = models.OneToOneField(IndexedFile, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='drawing_document')
    sap_metadata = models.ForeignKey(SapMetadata, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='documents')
    mapping_status = models.CharField(max_length=20, blank=True, default='')
    file_path = models.CharField(max_length=1000, blank=True, default='')
    file_size = models.BigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f"{self.document} - {self.title} ({self.version})"

    @property
    def effective_user(self):
        if self.user:
            return self.user.username
        return self.user_name or "N/A"
