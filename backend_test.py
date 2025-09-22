import requests
import sys
import json
from datetime import datetime
import time

class PillMixAPITester:
    def __init__(self, base_url="https://pillmix-checker.preview.emergentagent.com"):
        self.base_url = base_url
        self.api_url = f"{base_url}/api"
        self.token = None
        self.user_id = None
        self.tests_run = 0
        self.tests_passed = 0

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None):
        """Run a single API test"""
        url = f"{self.api_url}/{endpoint}"
        test_headers = {'Content-Type': 'application/json'}
        
        if headers:
            test_headers.update(headers)
        
        if self.token and 'Authorization' not in test_headers:
            test_headers['Authorization'] = f'Bearer {self.token}'

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        print(f"   Method: {method}")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=test_headers, timeout=30)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, timeout=30)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, timeout=30)
            elif method == 'DELETE':
                response = requests.delete(url, headers=test_headers, timeout=30)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json()
                    print(f"   Response: {json.dumps(response_data, indent=2)[:200]}...")
                    return True, response_data
                except:
                    return True, {}
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                try:
                    error_data = response.json()
                    print(f"   Error: {error_data}")
                except:
                    print(f"   Error: {response.text}")
                return False, {}

        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_register(self):
        """Test user registration"""
        timestamp = int(datetime.now().timestamp())
        test_data = {
            "username": f"testuser_{timestamp}",
            "email": f"test_{timestamp}@example.com",
            "password": "TestPass123!"
        }
        
        success, response = self.run_test(
            "User Registration",
            "POST",
            "auth/register",
            200,
            data=test_data
        )
        
        if success and 'token' in response and 'user_id' in response:
            self.token = response['token']
            self.user_id = response['user_id']
            print(f"   Token: {self.token[:20]}...")
            print(f"   User ID: {self.user_id}")
            return True
        return False

    def test_login(self):
        """Test user login with existing credentials"""
        # First register a user
        timestamp = int(datetime.now().timestamp())
        register_data = {
            "username": f"loginuser_{timestamp}",
            "email": f"login_{timestamp}@example.com",
            "password": "LoginPass123!"
        }
        
        # Register first
        success, _ = self.run_test(
            "Pre-Login Registration",
            "POST",
            "auth/register",
            200,
            data=register_data
        )
        
        if not success:
            return False
        
        # Now test login
        login_data = {
            "email": register_data["email"],
            "password": register_data["password"]
        }
        
        success, response = self.run_test(
            "User Login",
            "POST",
            "auth/login",
            200,
            data=login_data
        )
        
        if success and 'token' in response:
            # Update token for subsequent tests
            self.token = response['token']
            self.user_id = response['user_id']
            return True
        return False

    def test_invalid_login(self):
        """Test login with invalid credentials"""
        invalid_data = {
            "email": "nonexistent@example.com",
            "password": "wrongpassword"
        }
        
        success, _ = self.run_test(
            "Invalid Login",
            "POST",
            "auth/login",
            401,
            data=invalid_data
        )
        
        return success

    def test_medication_analysis(self):
        """Test medication analysis with AI integration"""
        if not self.token:
            print("❌ No token available for medication analysis test")
            return False
        
        # Test with sample medications
        medication_data = {
            "medications": [
                {
                    "name": "Lisinopril",
                    "dosage": "10mg",
                    "frequency": "once daily",
                    "medication_type": "prescription",
                    "instructions": "Take with food"
                },
                {
                    "name": "Vitamin D3",
                    "dosage": "1000 IU",
                    "frequency": "daily",
                    "medication_type": "supplement",
                    "instructions": ""
                }
            ]
        }
        
        print("   This test may take 10-30 seconds due to AI processing...")
        success, response = self.run_test(
            "Medication Analysis (AI Integration)",
            "POST",
            "medications/analyze",
            200,
            data=medication_data
        )
        
        if success:
            # Verify response structure
            required_fields = ['id', 'user_id', 'medications', 'warnings', 'timing_recommendations', 'general_advice', 'created_at']
            missing_fields = [field for field in required_fields if field not in response]
            
            if missing_fields:
                print(f"❌ Missing required fields in response: {missing_fields}")
                return False
            
            print(f"   Analysis ID: {response.get('id')}")
            print(f"   Warnings count: {len(response.get('warnings', []))}")
            print(f"   Timing recommendations count: {len(response.get('timing_recommendations', []))}")
            print(f"   General advice count: {len(response.get('general_advice', []))}")
            
            return True
        
        return False

    def test_medication_analysis_validation(self):
        """Test medication analysis with invalid data"""
        if not self.token:
            print("❌ No token available for validation test")
            return False
        
        # Test with empty medications list
        empty_data = {"medications": []}
        
        success, _ = self.run_test(
            "Empty Medications Analysis",
            "POST",
            "medications/analyze",
            500,  # Should fail with empty list
            data=empty_data
        )
        
        return success

    def test_history_endpoint(self):
        """Test getting analysis history"""
        if not self.token:
            print("❌ No token available for history test")
            return False
        
        success, response = self.run_test(
            "Analysis History",
            "GET",
            "medications/history",
            200
        )
        
        if success:
            print(f"   History items count: {len(response)}")
            if response:
                print(f"   Latest analysis ID: {response[0].get('id')}")
            return True
        
        return False

    def test_unauthorized_access(self):
        """Test accessing protected endpoints without token"""
        # Temporarily remove token
        original_token = self.token
        self.token = None
        
        success, _ = self.run_test(
            "Unauthorized Analysis Access",
            "POST",
            "medications/analyze",
            401,
            data={"medications": []}
        )
        
        # Restore token
        self.token = original_token
        return success

    def test_invalid_token(self):
        """Test accessing protected endpoints with invalid token"""
        # Use invalid token
        headers = {'Authorization': 'Bearer invalid_token_123'}
        
        success, _ = self.run_test(
            "Invalid Token Access",
            "GET",
            "medications/history",
            401,
            headers=headers
        )
        
        return success

def main():
    print("🧪 Starting PillMix Checker API Tests")
    print("=" * 50)
    
    tester = PillMixAPITester()
    
    # Test sequence
    tests = [
        ("User Registration", tester.test_register),
        ("User Login", tester.test_login),
        ("Invalid Login", tester.test_invalid_login),
        ("Unauthorized Access", tester.test_unauthorized_access),
        ("Invalid Token", tester.test_invalid_token),
        ("Medication Analysis (Core Feature)", tester.test_medication_analysis),
        ("Analysis Validation", tester.test_medication_analysis_validation),
        ("Analysis History", tester.test_history_endpoint),
    ]
    
    failed_tests = []
    
    for test_name, test_func in tests:
        print(f"\n{'='*20} {test_name} {'='*20}")
        try:
            if not test_func():
                failed_tests.append(test_name)
        except Exception as e:
            print(f"❌ Test '{test_name}' crashed: {str(e)}")
            failed_tests.append(test_name)
    
    # Print final results
    print(f"\n{'='*60}")
    print(f"📊 FINAL RESULTS")
    print(f"{'='*60}")
    print(f"Tests passed: {tester.tests_passed}/{tester.tests_run}")
    print(f"Success rate: {(tester.tests_passed/tester.tests_run)*100:.1f}%")
    
    if failed_tests:
        print(f"\n❌ Failed tests:")
        for test in failed_tests:
            print(f"   - {test}")
    else:
        print(f"\n✅ All tests passed!")
    
    return 0 if len(failed_tests) == 0 else 1

if __name__ == "__main__":
    sys.exit(main())