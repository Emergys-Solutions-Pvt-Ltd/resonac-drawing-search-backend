from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework import status
from api.models import CustomUser, DrawingDocument, PermissionItem, RolePermission

class ApiEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = CustomUser.objects.create_user(
            username='testuser',
            email='test@resonac.com',
            password='password123',
            role='Admin',
            status='Active'
        )
        self.doc = DrawingDocument.objects.create(
            st='A',
            document='DOC-999',
            version='v1.0',
            user_name='testuser',
            annotations_kv={'building': 'B-12', 'equipment': 'EQ-999'},
            drawing='DWG-999',
            title='Test Drawing Title',
            sub1='Eng',
            sub2='Test',
            status='Approved',
            file_name='test.pdf'
        )

    def test_token_obtain(self):
        url = reverse('token_obtain_pair')
        response = self.client.post(url, {'username': 'testuser', 'password': 'password123'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('user', response.data)

    def test_mock_data_endpoint(self):
        url = reverse('mock_data')
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('files', response.data)
        self.assertIn('users', response.data)
        self.assertIn('permissions', response.data)

    def test_documents_list(self):
        url = reverse('document-list')
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data), 1)

    def test_documents_search(self):
        url = reverse('document-list')
        response = self.client.get(url, {'search': 'Test Drawing'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['document'], 'DOC-999')
