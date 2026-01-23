# Frontend Integration Guide
## Kognitycs Invoice Extractor API v7.0.0

This guide provides everything your frontend team needs to integrate with the Invoice Extractor API.

---

## 📋 Table of Contents
1. [Quick Start](#quick-start)
2. [API Base URL](#api-base-url)
3. [CORS Configuration](#cors-configuration)
4. [Authentication](#authentication)
5. [Endpoints](#endpoints)
6. [Request/Response Examples](#requestresponse-examples)
7. [Error Handling](#error-handling)
8. [File Upload Guidelines](#file-upload-guidelines)
9. [Status Codes](#status-codes)
10. [Best Practices](#best-practices)
11. [TypeScript Types](#typescript-types)

---

## 🚀 Quick Start

### Base Configuration
```javascript
const API_BASE_URL = 'http://127.0.0.1:1234';
const API_VERSION = '7.0.0';
```

### Check API Health
```javascript
const response = await fetch(`${API_BASE_URL}/health`);
const health = await response.json();
console.log(health);
```

---

## 🌐 API Base URL

**Development**: `http://127.0.0.1:1234`

**Production**: Update to your production domain

All endpoints are relative to this base URL.

---

## 🔐 CORS Configuration

✅ **CORS is fully enabled** on the backend!

- **Allowed Origins**: `*` (all origins - configured for development)
- **Allowed Methods**: All HTTP methods (GET, POST, PUT, DELETE, etc.)
- **Allowed Headers**: All headers
- **Credentials**: Supported
- **Exposed Headers**: 
  - `X-Request-ID` - Unique request identifier
  - `X-Processing-Time` - Processing time in seconds
  - `X-API-Version` - API version

### Production Note
In production, the backend should update `allow_origins` from `["*"]` to specific frontend domains:
```python
allow_origins=["https://yourdomain.com", "https://app.yourdomain.com"]
```

---

## 🔑 Authentication

**Current Status**: No authentication required

**Future**: Authentication may be added in future versions. The API will communicate this via the `/api/info` endpoint.

---

## 📍 Endpoints

### 1. Root Endpoint
**GET** `/`

Returns API information and documentation links.

**Response**:
```json
{
  "message": "Welcome to Kognitycs Invoice Extractor API",
  "version": "7.0.0",
  "documentation": {
    "swagger_ui": "/docs",
    "redoc": "/redoc"
  },
  "health_check": "/health",
  "api_info": "/api/info",
  "support": "support@kognitycs.com"
}
```

---

### 2. Health Check
**GET** `/health`

Check the health status of the API and its dependencies.

**Response**:
```json
{
  "status": "healthy",
  "timestamp": "2026-01-23T12:33:17",
  "version": "7.0.0",
  "services": {
    "database": {
      "status": "healthy",
      "message": "Connected"
    },
    "openai": {
      "status": "healthy"
    },
    "invoice_folder": {
      "status": "accessible",
      "path": "D:\\kogyntices\\Invoice_PDF_Extractor\\INVOICE-FILES"
    }
  }
}
```

**Status Values**:
- `healthy` - All systems operational
- `degraded` - Some services unavailable
- `unhealthy` - Critical services down

---

### 3. API Information
**GET** `/api/info`

Get API capabilities, limits, and configuration details.

**Response**:
```json
{
  "api_name": "Kognitycs Invoice Extractor API",
  "version": "7.0.0",
  "environment": "development",
  "capabilities": {
    "supported_formats": [".pdf", ".png", ".jpg", ".jpeg", ".webp"],
    "max_file_size_mb": 10,
    "features": [
      "Invoice validation",
      "Multi-page PDF support",
      "Handwritten invoice detection",
      "Multi-language support",
      "Line item extraction",
      "MySQL storage",
      "Batch processing"
    ]
  },
  "endpoints": {
    "extract": {
      "method": "POST",
      "path": "/extract",
      "description": "Upload single invoice file",
      "accepts": [".pdf", ".png", ".jpg", ".jpeg", ".webp"],
      "max_size_mb": 10
    },
    "extract_folder": {
      "method": "POST",
      "path": "/extract-folder",
      "description": "Process all invoices from today in server folder",
      "note": "Server-side processing only"
    }
  },
  "cors": {
    "enabled": true,
    "allowed_origins": "*",
    "note": "Update to specific domains in production"
  },
  "rate_limits": {
    "note": "No rate limits currently configured",
    "recommendation": "Implement rate limiting for production"
  }
}
```

---

### 4. Extract Invoice (Single File Upload)
**POST** `/extract`

Upload and extract data from a single invoice file.

**Request**:
- **Content-Type**: `multipart/form-data`
- **Body**: Form data with file field named `file`

**Supported Formats**: PDF, PNG, JPG, JPEG, WEBP

**Max File Size**: 10MB

**Success Response** (HTTP 200):
```json
{
  "filename": "invoice.pdf",
  "page_count": 1,
  "invoices": [
    {
      "VendorName": "ABC Corporation",
      "VendorAddress": "123 Main St, City, State",
      "VendorGST_TaxID": "GST123456789",
      "VendorEmail": "billing@abc.com",
      "VendorPhone": "+1-234-567-8900",
      "InvoiceNumber": "INV-2024-001",
      "InvoiceDate": "2024-01-15",
      "DueDate": "2024-02-15",
      "PurchaseOrderNumber": "PO-12345",
      "Currency": "USD",
      "Subtotal": 1000.00,
      "Discount": 50.00,
      "TaxType": "GST",
      "TaxRate": 18.00,
      "TaxAmount": 171.00,
      "GrandTotal": 1121.00,
      "PaymentTerms": "Net 30",
      "BankDetails": "Bank: XYZ Bank, Acc: 1234567890",
      "Notes": "Thank you for your business",
      "DetectedLanguage": "en",
      "InvoiceItems": [
        {
          "LineNumber": 1,
          "Description": "Product A",
          "Quantity": 10,
          "UnitPrice": 100.00,
          "TaxAmount": 180.00,
          "LineTotal": 1000.00
        }
      ],
      "page": 1
    }
  ],
  "status": "success",
  "processing_time_seconds": 2.45,
  "db_stored": true,
  "timestamp": "2026-01-23T12:33:17"
}
```

**Error Responses**:

**Unsupported File Type** (HTTP 400):
```json
{
  "error": "Unsupported file type",
  "message": "Allowed formats: .pdf, .png, .jpg, .jpeg, .webp",
  "uploaded_extension": ".txt",
  "status": "failed",
  "timestamp": "2026-01-23T12:33:17"
}
```

**File Too Large** (HTTP 413):
```json
{
  "error": "File too large",
  "message": "Maximum file size is 10.0MB",
  "status": "failed",
  "timestamp": "2026-01-23T12:33:17"
}
```

**Not an Invoice** (HTTP 422):
```json
{
  "error": "Uploaded file does not appear to be a valid invoice.",
  "processing_time_seconds": 1.23,
  "status": "failed",
  "timestamp": "2026-01-23T12:33:17"
}
```

**Image Not Readable** (HTTP 422):
```json
{
  "error": "Invoice image is not readable. Please upload a clearer file.",
  "processing_time_seconds": 0.98,
  "status": "failed",
  "timestamp": "2026-01-23T12:33:17"
}
```

---

### 6. List Invoices
**GET** `/invoices`

Retrieve a paginated list of processed invoices.

**Query Parameters**:
- `page`: Page number (default: 1)
- `limit`: Items per page (default: 10)
- `search`: Filter by filename, vendor, or invoice number
- `date_from`: Filter by start date (YYYY-MM-DD)
- `date_to`: Filter by end date (YYYY-MM-DD)

**Response**:
```json
{
  "data": [
    {
      "id": 15,
      "filename": "inv_001.pdf",
      "vendor_name": "Tech Corp",
      "invoice_date": "2024-01-20",
      "grand_total": 5000.00,
      "line_item_count": 3,
      "processed_at": "2026-01-23T12:00:00"
    }
  ],
  "pagination": {
    "page": 1,
    "limit": 10,
    "total_records": 50,
    "total_pages": 5
  },
  "status": "success"
}
```

---

### 7. Get Invoice Details
**GET** `/invoices/{id}`

Get full details for a specific invoice, including all line items and original raw data.

**Response**:
```json
{
  "status": "success",
  "invoice_summary": {
    "id": 15,
    "filename": "inv_001.pdf",
    "vendor_name": "Tech Corp",
    "grand_total": 5000.00,
    "processed_at": "2026-01-23T12:00:00"
  },
  "rows": [ ... ], // SQL Record Rows
  "raw_extraction_data": { ... } // Original JSON structure
}
```

---

### 8. Dashboard Stats
**GET** `/dashboard/stats`

Get summary statistics for dashboard display.

**Response**:
```json
{
  "total_processed": 150,
  "total_value_extracted": 150000.50,
  "recent_invoices": [
    { "filename": "inv_005.pdf", "grand_total": 200.00, ... }
  ]
}
```

---

### 9. Extract from Folder (Server-side Batch Processing)
**POST** `/extract-folder`

Process all invoice files modified today in the configured server folder.

**Note**: This is for server-side batch processing. Frontend typically won't use this endpoint unless you have a specific use case.

**Success Response** (HTTP 200):
```json
{
  "status": "completed",
  "date_processed": "2026-01-23",
  "files_found_today": 5,
  "successful_pages": 8,
  "failed_files": 1,
  "total_processing_time_seconds": 15.32,
  "details": [
    {
      "file": "invoice1.pdf",
      "result": {
        "filename": "invoice1.pdf",
        "page_count": 2,
        "invoices": [...],
        "status": "success",
        "processing_time_seconds": 3.45,
        "db_stored": true
      }
    }
  ]
}
```

---

## 📤 Request/Response Examples

### JavaScript (Fetch API)

```javascript
async function extractInvoice(file) {
  const formData = new FormData();
  formData.append('file', file);

  try {
    const response = await fetch('http://127.0.0.1:1234/extract', {
      method: 'POST',
      body: formData,
      // Note: Don't set Content-Type header, browser will set it with boundary
    });

    // Check custom headers
    const requestId = response.headers.get('X-Request-ID');
    const processingTime = response.headers.get('X-Processing-Time');
    const apiVersion = response.headers.get('X-API-Version');

    console.log(`Request ID: ${requestId}`);
    console.log(`Processing Time: ${processingTime}s`);
    console.log(`API Version: ${apiVersion}`);

    const data = await response.json();

    if (response.ok) {
      // Success - data contains invoice information
      console.log('Invoice extracted successfully:', data);
      return { success: true, data };
    } else {
      // Error - data contains error details
      console.error('Error extracting invoice:', data);
      return { success: false, error: data };
    }
  } catch (error) {
    console.error('Network error:', error);
    return { success: false, error: { message: 'Network error occurred' } };
  }
}

// Usage
const fileInput = document.getElementById('invoice-file');
fileInput.addEventListener('change', async (e) => {
  const file = e.target.files[0];
  if (file) {
    const result = await extractInvoice(file);
    if (result.success) {
      // Handle success
      displayInvoiceData(result.data);
    } else {
      // Handle error
      showErrorMessage(result.error.error || result.error.message);
    }
  }
});
```

### React Example with Axios

```javascript
import axios from 'axios';
import { useState } from 'react';

const API_BASE_URL = 'http://127.0.0.1:1234';

function InvoiceUploader() {
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  const handleFileChange = (e) => {
    setFile(e.target.files[0]);
    setError(null);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    
    if (!file) {
      setError('Please select a file');
      return;
    }

    // Validate file type
    const allowedTypes = ['.pdf', '.png', '.jpg', '.jpeg', '.webp'];
    const fileExt = '.' + file.name.split('.').pop().toLowerCase();
    
    if (!allowedTypes.includes(fileExt)) {
      setError(`Invalid file type. Allowed: ${allowedTypes.join(', ')}`);
      return;
    }

    // Validate file size (10MB)
    if (file.size > 10 * 1024 * 1024) {
      setError('File too large. Maximum size is 10MB');
      return;
    }

    setLoading(true);
    setError(null);
    setResult(null);

    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await axios.post(`${API_BASE_URL}/extract`, formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });

      // Log custom headers
      console.log('Request ID:', response.headers['x-request-id']);
      console.log('Processing Time:', response.headers['x-processing-time']);

      setResult(response.data);
    } catch (err) {
      if (err.response) {
        // Server responded with error
        setError(err.response.data.error || err.response.data.message || 'An error occurred');
      } else if (err.request) {
        // Request made but no response
        setError('No response from server. Please check your connection.');
      } else {
        // Other errors
        setError('An unexpected error occurred');
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <form onSubmit={handleSubmit}>
        <input 
          type="file" 
          onChange={handleFileChange}
          accept=".pdf,.png,.jpg,.jpeg,.webp"
          disabled={loading}
        />
        <button type="submit" disabled={loading || !file}>
          {loading ? 'Processing...' : 'Extract Invoice'}
        </button>
      </form>

      {error && (
        <div className="error">
          <strong>Error:</strong> {error}
        </div>
      )}

      {result && result.status === 'success' && (
        <div className="success">
          <h3>Invoice Extracted Successfully!</h3>
          <p>Filename: {result.filename}</p>
          <p>Pages: {result.page_count}</p>
          <p>Processing Time: {result.processing_time_seconds}s</p>
          <p>Stored in DB: {result.db_stored ? 'Yes' : 'No'}</p>
          
          {result.invoices.map((invoice, idx) => (
            <div key={idx}>
              <h4>Invoice #{invoice.InvoiceNumber}</h4>
              <p>Vendor: {invoice.VendorName}</p>
              <p>Total: {invoice.Currency} {invoice.GrandTotal}</p>
              {/* Display more fields as needed */}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default InvoiceUploader;
```

---

## ⚠️ Error Handling

### Error Response Structure

All error responses follow this consistent format:

```json
{
  "error": "Error title",
  "message": "Detailed error message (optional)",
  "status": "failed",
  "timestamp": "2026-01-23T12:33:17",
  "path": "/extract",
  "status_code": 400
}
```

### Common Error Scenarios

| Error | HTTP Status | Cause | Solution |
|-------|-------------|-------|----------|
| Unsupported file type | 400 | File extension not in allowed list | Use PDF, PNG, JPG, JPEG, or WEBP |
| File too large | 413 | File size > 10MB | Compress or resize the file |
| Not an invoice | 422 | File is not a valid invoice | Upload an actual invoice document |
| Image not readable | 422 | Image is blurry/corrupt | Upload a clearer image |
| Request validation failed | 422 | Invalid request format | Check API documentation |
| Internal server error | 500 | Server-side issue | Contact support |

### Error Handling Best Practices

```javascript
async function handleApiCall(apiFunction) {
  try {
    const response = await apiFunction();
    
    if (response.ok) {
      const data = await response.json();
      
      // Check for application-level errors
      if (data.status === 'failed' || data.error) {
        return {
          success: false,
          error: data.error || 'Processing failed',
          details: data
        };
      }
      
      return { success: true, data };
    } else {
      // HTTP error
      const errorData = await response.json();
      return {
        success: false,
        error: errorData.error || `HTTP ${response.status}`,
        statusCode: response.status,
        details: errorData
      };
    }
  } catch (error) {
    // Network or parsing error
    return {
      success: false,
      error: 'Network error or server unavailable',
      details: error.message
    };
  }
}
```

---

## 📁 File Upload Guidelines

### Supported Formats
- PDF (`.pdf`)
- PNG (`.png`)
- JPG/JPEG (`.jpg`, `.jpeg`)
- WEBP (`.webp`)

### File Size Limits
- **Maximum**: 10MB per file
- **Recommendation**: Keep files under 5MB for faster processing

### File Quality Requirements
- **Resolution**: Minimum 150 DPI recommended
- **Clarity**: Text should be clearly readable
- **Format**: Standard invoice format (not receipts, quotes, or POs)

### Client-Side Validation Example

```javascript
function validateFile(file) {
  const errors = [];
  
  // Check file exists
  if (!file) {
    errors.push('No file selected');
    return errors;
  }
  
  // Check file type
  const allowedTypes = ['application/pdf', 'image/png', 'image/jpeg', 'image/webp'];
  if (!allowedTypes.includes(file.type)) {
    errors.push('Invalid file type. Please upload PDF, PNG, JPG, or WEBP');
  }
  
  // Check file size (10MB)
  const maxSize = 10 * 1024 * 1024;
  if (file.size > maxSize) {
    errors.push(`File too large. Maximum size is ${maxSize / (1024 * 1024)}MB`);
  }
  
  // Check file extension (additional check)
  const allowedExtensions = ['.pdf', '.png', '.jpg', '.jpeg', '.webp'];
  const fileExt = '.' + file.name.split('.').pop().toLowerCase();
  if (!allowedExtensions.includes(fileExt)) {
    errors.push('Invalid file extension');
  }
  
  return errors;
}

// Usage
const file = fileInput.files[0];
const errors = validateFile(file);

if (errors.length > 0) {
  alert(errors.join('\n'));
} else {
  // Proceed with upload
  extractInvoice(file);
}
```

---

## 📊 Status Codes

| Status Code | Meaning | When It Occurs |
|-------------|---------|----------------|
| 200 | OK | Successful extraction |
| 400 | Bad Request | Invalid file type, missing folder |
| 404 | Not Found | No files found (folder endpoint) |
| 413 | Payload Too Large | File exceeds 10MB |
| 422 | Unprocessable Entity | Valid request but processing failed (not an invoice, unclear image) |
| 500 | Internal Server Error | Unexpected server error |

---

## ✅ Best Practices

### 1. Always Check Health Before Operations
```javascript
async function checkApiHealth() {
  const response = await fetch('http://127.0.0.1:1234/health');
  const health = await response.json();
  return health.status === 'healthy';
}

// Before uploading
if (await checkApiHealth()) {
  // Proceed with upload
} else {
  // Show error to user
  alert('API is currently unavailable');
}
```

### 2. Implement Progress Indicators
```javascript
async function uploadWithProgress(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const formData = new FormData();
    formData.append('file', file);

    xhr.upload.addEventListener('progress', (e) => {
      if (e.lengthComputable) {
        const percentComplete = (e.loaded / e.total) * 100;
        onProgress(percentComplete);
      }
    });

    xhr.addEventListener('load', () => {
      if (xhr.status === 200) {
        resolve(JSON.parse(xhr.responseText));
      } else {
        reject(JSON.parse(xhr.responseText));
      }
    });

    xhr.addEventListener('error', () => reject({ error: 'Network error' }));

    xhr.open('POST', 'http://127.0.0.1:1234/extract');
    xhr.send(formData);
  });
}
```

### 3. Use Custom Headers for Debugging
```javascript
fetch('http://127.0.0.1:1234/extract', {
  method: 'POST',
  body: formData
})
.then(response => {
  // Log custom headers for debugging
  console.log('Request ID:', response.headers.get('X-Request-ID'));
  console.log('Processing Time:', response.headers.get('X-Processing-Time'));
  console.log('API Version:', response.headers.get('X-API-Version'));
  
  return response.json();
});
```

### 4. Implement Retry Logic for Network Errors
```javascript
async function fetchWithRetry(url, options, maxRetries = 3) {
  for (let i = 0; i < maxRetries; i++) {
    try {
      const response = await fetch(url, options);
      return response;
    } catch (error) {
      if (i === maxRetries - 1) throw error;
      
      // Wait before retrying (exponential backoff)
      await new Promise(resolve => setTimeout(resolve, Math.pow(2, i) * 1000));
    }
  }
}
```

### 5. Handle Large Files Gracefully
```javascript
// Show warning for large files
if (file.size > 5 * 1024 * 1024) {
  const proceed = confirm(
    'This file is large and may take longer to process. Continue?'
  );
  if (!proceed) return;
}
```

---

## 🔧 TypeScript Types

For TypeScript projects, use these type definitions:

```typescript
// API Response Types

interface ApiHealth {
  status: 'healthy' | 'degraded' | 'unhealthy';
  timestamp: string;
  version: string;
  services: {
    database: {
      status: string;
      message: string;
    };
    openai: {
      status: string;
    };
    invoice_folder: {
      status: string;
      path: string;
    };
  };
}

interface InvoiceItem {
  LineNumber: number;
  Description: string;
  Quantity: number | null;
  UnitPrice: number | null;
  TaxAmount: number | null;
  LineTotal: number | null;
}

interface Invoice {
  VendorName: string | null;
  VendorAddress: string | null;
  VendorGST_TaxID: string | null;
  VendorEmail: string | null;
  VendorPhone: string | null;
  InvoiceNumber: string | null;
  InvoiceDate: string | null;
  DueDate: string | null;
  PurchaseOrderNumber: string | null;
  Currency: string | null;
  Subtotal: number | null;
  Discount: number | null;
  TaxType: string | null;
  TaxRate: number | null;
  TaxAmount: number | null;
  GrandTotal: number | null;
  PaymentTerms: string | null;
  BankDetails: string | null;
  Notes: string | null;
  DetectedLanguage: string;
  InvoiceItems: InvoiceItem[];
  page: number;
}

interface ExtractSuccessResponse {
  filename: string;
  page_count: number;
  invoices: Invoice[];
  status: 'success';
  processing_time_seconds: number;
  db_stored: boolean;
  timestamp: string;
}

interface ExtractErrorResponse {
  error: string;
  message?: string;
  status: 'failed';
  processing_time_seconds?: number;
  timestamp: string;
  path?: string;
  status_code?: number;
  uploaded_extension?: string;
}

type ExtractResponse = ExtractSuccessResponse | ExtractErrorResponse;

interface ApiInfo {
  api_name: string;
  version: string;
  environment: string;
  capabilities: {
    supported_formats: string[];
    max_file_size_mb: number;
    features: string[];
  };
  endpoints: {
    extract: {
      method: string;
      path: string;
      description: string;
      accepts: string[];
      max_size_mb: number;
    };
    extract_folder: {
      method: string;
      path: string;
      description: string;
      note: string;
    };
  };
  cors: {
    enabled: boolean;
    allowed_origins: string;
    note: string;
  };
  rate_limits: {
    note: string;
    recommendation: string;
  };
}

// Helper function types
type ExtractInvoice = (file: File) => Promise<ExtractResponse>;
type CheckHealth = () => Promise<ApiHealth>;
type GetApiInfo = () => Promise<ApiInfo>;

// Usage example
const extractInvoice: ExtractInvoice = async (file) => {
  const formData = new FormData();
  formData.append('file', file);
  
  const response = await fetch('http://127.0.0.1:1234/extract', {
    method: 'POST',
    body: formData,
  });
  
  return response.json();
};
```

---

## 🔍 Testing the API

### Using cURL

```bash
# Health check
curl http://127.0.0.1:1234/health

# API info
curl http://127.0.0.1:1234/api/info

# Upload invoice
curl -X POST http://127.0.0.1:1234/extract \
  -F "file=@/path/to/invoice.pdf" \
  -v
```

### Using Postman

1. Create new request
2. Set method to `POST`
3. URL: `http://127.0.0.1:1234/extract`
4. Body → form-data
5. Add key `file` with type `File`
6. Select your invoice file
7. Send request

---

## 📞 Support

For issues or questions:
- **Email**: support@kognitycs.com
- **API Documentation**: http://127.0.0.1:1234/docs
- **ReDoc**: http://127.0.0.1:1234/redoc

---

## 🔄 Version History

### v7.0.0 (Current)
- ✅ CORS fully enabled
- ✅ Comprehensive error handling
- ✅ Custom response headers (X-Request-ID, X-Processing-Time, X-API-Version)
- ✅ Health check endpoint
- ✅ API info endpoint
- ✅ Consistent error response format
- ✅ Enhanced documentation
- ✅ Request logging middleware  
- ✅ Proper HTTP status codes

---

## 📝 Notes

1. **CORS**: Currently allows all origins (`*`). In production, this should be restricted to your frontend domain(s).

2. **File Size**: 10MB limit is enforced both client-side (recommended) and server-side (required).

3. **Processing Time**: Varies based on file size and complexity. Typical range: 1-5 seconds per page.

4. **Database Storage**: All successfully extracted invoices are automatically stored in MySQL.

5. **Error Messages**: All error messages are user-friendly and can be displayed directly to end users.

6. **Multi-language Support**: The API detects invoice language automatically but processes all languages.

7. **Handwritten Invoices**: The API attempts to process handwritten invoices but may return errors if text is unclear.

---

**End of Frontend Integration Guide**
