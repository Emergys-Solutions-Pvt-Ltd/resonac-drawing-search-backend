from django.core.management.base import BaseCommand
from api.models import CustomUser, PermissionItem, RolePermission, DrawingDocument
import os
import shutil
from django.conf import settings

class Command(BaseCommand):
    help = "Seeds initial database data for Resonac Drawing Search (Users, Permissions, Roles, Drawing Documents with Annotations)"

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.NOTICE("Starting database seeding..."))

        # 1. Create Superuser / Admin
        admin_user, created = CustomUser.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@resonac.com",
                "first_name": "System",
                "last_name": "Administrator",
                "role": "Admin",
                "status": "Active",
                "is_staff": True,
                "is_superuser": True,
                "avatar_color": "#8b5cf6",
                "last_active": "Just now",
            }
        )
        if created:
            admin_user.set_password("admin123")
            admin_user.save()
            self.stdout.write(self.style.SUCCESS("Created admin superuser: admin / admin123"))
        else:
            self.stdout.write("Superuser 'admin' already exists.")

        # 2. Permissions
        permissions_data = [
            { "key": "search", "name": "Search drawings", "description": "Search drawing documents by number, type, or title." },
            { "key": "view", "name": "View drawings", "description": "View full drawing details, version history, and previews." },
            { "key": "download", "name": "Download drawings", "description": "Download source files or PDFs for offline usage." },
            { "key": "manage_users", "name": "Manage Users", "description": "Add, modify roles, and change system access status for users." },
            { "key": "manage_metadata", "name": "Manage MetaData", "description": "Add, edit, or configure drawing metadata and annotations." }
        ]

        perm_objects = {}
        for p in permissions_data:
            perm_obj, _ = PermissionItem.objects.get_or_create(
                key=p["key"],
                defaults={"name": p["name"], "description": p["description"]}
            )
            perm_objects[p["key"]] = perm_obj
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(permissions_data)} permission items."))

        # 3. Role Permissions
        role_permissions_data = {
            "Admin": {
                "perms": ["search", "view", "download", "manage_users", "manage_metadata"],
                "desc": "Full access to view, download, manage users, and configure drawing metadata."
            },
            "Engineer": {
                "perms": ["search", "view", "download"],
                "desc": "Access to search, view details, and download drawing assets. No management rights."
            },
            "Viewer": {
                "perms": ["search", "view"],
                "desc": "Read-only access to search and view drawing details. Download disabled."
            }
        }

        for role_name, role_info in role_permissions_data.items():
            role_obj, _ = RolePermission.objects.get_or_create(
                role=role_name,
                defaults={"description": role_info["desc"]}
            )
            role_obj.permissions.set([perm_objects[k] for k in role_info["perms"] if k in perm_objects])
            role_obj.save()
        self.stdout.write(self.style.SUCCESS("Seeded role permissions mapping."))

        # 4. Users
        users_data = [
            { "username": "alice.smith", "name": "Alice Smith", "email": "alice.smith@resonac.com", "role": "Admin", "status": "Active", "avatarColor": "#8b5cf6" },
            { "username": "bob.johnson", "name": "Bob Johnson", "email": "bob.johnson@resonac.com", "role": "Engineer", "status": "Active", "avatarColor": "#0ea5e9" },
            { "username": "charlie.brown", "name": "Charlie Brown", "email": "charlie.brown@resonac.com", "role": "Viewer", "status": "Active", "avatarColor": "#64748b" },
            { "username": "diana.prince", "name": "Diana Prince", "email": "diana.prince@resonac.com", "role": "Engineer", "status": "Inactive", "avatarColor": "#0ea5e9" },
            { "username": "evan.wright", "name": "Evan Wright", "email": "evan.wright@resonac.com", "role": "Viewer", "status": "Active", "avatarColor": "#64748b" },
            { "username": "fiona.gallagher", "name": "Fiona Gallagher", "email": "fiona.g@resonac.com", "role": "Engineer", "status": "Active", "avatarColor": "#0ea5e9" }
        ]

        for u in users_data:
            user_obj, u_created = CustomUser.objects.get_or_create(
                username=u["username"],
                defaults={
                    "email": u["email"],
                    "first_name": u["name"].split()[0],
                    "last_name": u["name"].split()[-1] if len(u["name"].split()) > 1 else "",
                    "role": u["role"],
                    "status": u["status"],
                    "avatar_color": u["avatarColor"],
                    "last_active": "Recently",
                }
            )
            if u_created:
                user_obj.set_password("password123")
                user_obj.save()
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(users_data)} test users."))

        # 5. Clear All Existing Drawing Documents from DB
        self.stdout.write(self.style.WARNING("Clearing all existing Drawing Document records from DB..."))
        deleted_count, _ = DrawingDocument.objects.all().delete()
        self.stdout.write(self.style.SUCCESS(f"Deleted {deleted_count} existing Drawing Document records."))

        # 6. Create Drawing Documents for all files from api/assets/dwg_samples
        dwg_samples_dir = os.path.join(settings.BASE_DIR, "api", "assets", "dwg_samples")
        media_drawings_dir = os.path.join(settings.MEDIA_ROOT, "drawings")
        os.makedirs(media_drawings_dir, exist_ok=True)

        if not os.path.exists(dwg_samples_dir):
            self.stdout.write(self.style.ERROR(f"Directory not found: {dwg_samples_dir}"))
            return

        sample_files = sorted([
            f for f in os.listdir(dwg_samples_dir)
            if os.path.isfile(os.path.join(dwg_samples_dir, f)) and not f.endswith('.md')
        ])

        self.stdout.write(self.style.NOTICE(f"Found {len(sample_files)} sample files in dwg_samples."))

        buildings = ['B-05', 'B-12', 'B-18', 'C-02', 'Site-A', 'Condo-X', 'HQ-1']
        equipments = ['EQ-044', 'EQ-101', 'EQ-201', 'EQ-551', 'EQ-909', 'EQ-120']
        user_names = ['ANahar', 'RKumar', 'PLee', 'JSmith', 'TBrown', 'OWright', 'alice.smith', 'bob.johnson', 'charlie.brown', 'fiona.gallagher']
        versions = ['v1.0', 'v1.1', 'v1.2', 'v2.0', 'v2.4', 'v3.0', 'v3.1', 'v4.2']
        statuses = ['Approved', 'Approved', 'Approved', 'Approved', 'Draft', 'Pending', 'Archived']
        manufacturers = ['Autodesk', 'Resonac Engineering', 'Acme Corp', 'Caterpillar', 'General Electric', 'Skylight Co', 'Herman Miller']
        cost_centers = ['50012', '4001', '3004', '1001', '6009', '2002']
        func_locations = ['LOC-B05-F1', 'SITE-A-NORTH', 'LOC-PIPE-B18', 'LOC-C02-GRID', 'HQ-FL-01', 'LOC-CONDO-ROOF']

        created_docs = []
        for idx, file_name in enumerate(sample_files, start=1):
            src_file_path = os.path.join(dwg_samples_dir, file_name)
            dst_file_path = os.path.join(media_drawings_dir, file_name)
            
            # Copy sample file to media/drawings if not present
            if not os.path.exists(dst_file_path):
                shutil.copy2(src_file_path, dst_file_path)

            ext = os.path.splitext(file_name)[1].lstrip('.').lower()
            base_name = os.path.splitext(file_name)[0]
            
            # Clean title
            title = base_name.replace('_', ' ').replace('-', ' ').title()
            if ext in ['dxf', 'dwf', 'bak']:
                title = f"{title} ({ext.upper()})"

            # Classification
            f_upper = file_name.upper()
            if file_name.startswith('SD-'):
                sub1, sub2 = 'Storm Drainage', 'Civil Details'
                disc = 'CIVIL'
                doc_code = f"SD-{idx:03d}"
            elif file_name.startswith('SS-'):
                sub1, sub2 = 'Sanitary Sewer', 'Piping & Septic'
                disc = 'MECH'
                doc_code = f"SS-{idx:03d}"
            elif file_name.startswith('ST-'):
                sub1 = 'Street & Traffic'
                sub2 = 'Signal & Electrical' if ('SIGNAL' in f_upper or 'LIGHT' in f_upper or 'CABINET' in f_upper) else 'Roadway & Curb'
                disc = 'ELEC' if ('SIGNAL' in f_upper or 'LIGHT' in f_upper or 'CABINET' in f_upper) else 'CIVIL'
                doc_code = f"ST-{idx:03d}"
            elif '3D' in f_upper or 'VISUALIZATION' in f_upper or 'CONDOMINIUM' in f_upper:
                sub1, sub2 = '3D & Visualization', 'Rendering'
                disc = 'ARCH'
                doc_code = f"DWG-3D-{idx:03d}"
            elif any(geo in file_name for geo in ['arc_', 'circle_', 'ellipse_', 'line_', 'point2d_', 'point3d_', 'polyline2d_']):
                sub1, sub2 = 'CAD Geometry', 'Primitives & Vectors'
                disc = 'CAD'
                doc_code = f"DWG-GEO-{idx:03d}"
            elif any(m in file_name.lower() for m in ['pump', 'wheel', 'gripper', 'shaft', 'lever', 'plate', 'tray', 'trolley', 'robot', 'mechanical', 'gear']):
                sub1, sub2 = 'Mechanical Equipment', 'Machine Component'
                disc = 'MECH'
                doc_code = f"DWG-MCH-{idx:03d}"
            elif 'architectural' in file_name.lower() or 'title_block' in file_name.lower():
                sub1, sub2 = 'Architectural', 'Floor & Structure'
                disc = 'ARCH'
                doc_code = f"DWG-ARC-{idx:03d}"
            else:
                sub1, sub2 = 'General Engineering', 'Layout'
                disc = 'GEN'
                doc_code = f"DWG-{idx:03d}"

            author_name = user_names[idx % len(user_names)]
            user_obj = CustomUser.objects.filter(username=author_name).first()
            version = versions[idx % len(versions)]
            status = statuses[idx % len(statuses)]
            st = 'A' if status in ['Approved', 'Archived'] else 'B'
            building = buildings[idx % len(buildings)]
            equipment = equipments[idx % len(equipments)]
            mfg = manufacturers[idx % len(manufacturers)]
            cost_c = cost_centers[idx % len(cost_centers)]
            floc = func_locations[idx % len(func_locations)]
            wbs_code = f"WBS-{disc[:3]}-{idx:03d}"

            tag_list = [disc.lower(), ext, sub1.lower().replace(' ', '_')]
            if 'step' in file_name.lower():
                tag_list.append('step_control')
            if 'pressure' in file_name.lower():
                tag_list.append('Pressure Main Connection')
            if 'imperial' in file_name.lower():
                tag_list.append('imperial')

            doc = DrawingDocument(
                st=st,
                document=doc_code,
                version=version,
                user=user_obj,
                user_name=author_name,
                drawing=f"DWG-REF-{idx:03d}",
                title=title,
                sub1=sub1,
                sub2=sub2,
                manufacturer=mfg,
                discipline_code=disc,
                cost_center=cost_c,
                wbs=wbs_code,
                functional_location=floc,
                keywords=f"{sub1}, {sub2}, {disc}, CAD, {ext.upper()}",
                annotations_kv={"building": building, "equipment": equipment, "units": "Imperial" if "imperial" in file_name.lower() else "Metric", "format": ext.upper()},
                tags=tag_list,
                status=status,
                file_name=file_name,
                document_file=f"drawings/{file_name}"
            )
            created_docs.append(doc)

        DrawingDocument.objects.bulk_create(created_docs)
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(created_docs)} Drawing Documents from dwg_samples."))
        self.stdout.write(self.style.SUCCESS("Database seeding completed successfully!"))


