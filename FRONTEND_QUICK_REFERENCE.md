# Frontend Quick Reference
## Kognitycs Invoice Extractor API v7.0.0

Quick copy-paste code snippets for common operations.

---

## 🚀 Basic Setup

```javascript
const API_URL = 'http://127.0.0.1:1234';
```

---

## 📤 Upload Invoice (Vanilla JavaScript)

```javascript
async function uploadInvoice(file) {
  const formData = new FormData();
  formData.append('file', file);
  
  const response = await fetch(`${API_URL}/extract`, {
    method: 'POST',
    body: formData
  });
  
  return await response.json();
}

// Usage
document.getElementById('fileInput').addEventListener('change', async (e) => {
  const file = e.target.files[0];
  const result = await uploadInvoice(file);
  console.log(result);
});
```

---

## ⚛️ React Hook

```javascript
import { useState } from 'react';

function useInvoiceExtractor() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [data, setData] = useState(null);

  const extract = async (file) => {
    setLoading(true);
    setError(null);
    
    const formData = new FormData();
    formData.append('file', file);
    
    try {
      const response = await fetch('http://127.0.0.1:1234/extract', {
        method: 'POST',
        body: formData
      });
      
      const result = await response.json();
      
      if (response.ok && result.status === 'success') {
        setData(result);
      } else {
        setError(result.error || 'Processing failed');
      }
    } catch (err) {
      setError('Network error');
    } finally {
      setLoading(false);
    }
  };

  return { extract, loading, error, data };
}

// Usage in component
function InvoiceUploader() {
  const { extract, loading, error, data } = useInvoiceExtractor();
  
  const handleFileChange = (e) => {
    const file = e.target.files[0];
    if (file) extract(file);
  };
  
  return (
    <div>
      <input type="file" onChange={handleFileChange} disabled={loading} />
      {loading && <p>Processing...</p>}
      {error && <p>Error: {error}</p>}
      {data && <pre>{JSON.stringify(data, null, 2)}</pre>}
    </div>
  );
}
```

---

## 🔍 Check API Health

```javascript
async function checkHealth() {
  const response = await fetch('http://127.0.0.1:1234/health');
  const health = await response.json();
  return health.status === 'healthy';
}

// Usage
if (await checkHealth()) {
  console.log('API is ready');
}
```

---

## ✅ Client-Side Validation

```javascript
function validateFile(file) {
  if (!file) return 'No file selected';
  
  // Check type
  const allowed = ['.pdf', '.png', '.jpg', '.jpeg', '.webp'];
  const ext = '.' + file.name.split('.').pop().toLowerCase();
  if (!allowed.includes(ext)) {
    return `Invalid file type. Allowed: ${allowed.join(', ')}`;
  }
  
  // Check size (10MB)
  if (file.size > 10 * 1024 * 1024) {
    return 'File too large (max 10MB)';
  }
  
  return null; // Valid
}

// Usage
const error = validateFile(file);
if (error) {
  alert(error);
} else {
  uploadInvoice(file);
}
```

---

## 📊 Display Results

```javascript
function displayInvoice(data) {
  if (!data.invoices || data.invoices.length === 0) {
    return '<p>No invoice data found</p>';
  }
  
  const invoice = data.invoices[0];
  
  return `
    <div class="invoice-result">
      <h3>Invoice #${invoice.InvoiceNumber || 'N/A'}</h3>
      
      <div class="vendor-info">
        <h4>Vendor</h4>
        <p><strong>Name:</strong> ${invoice.VendorName || 'N/A'}</p>
        <p><strong>Email:</strong> ${invoice.VendorEmail || 'N/A'}</p>
        <p><strong>Phone:</strong> ${invoice.VendorPhone || 'N/A'}</p>
      </div>
      
      <div class="amounts">
        <h4>Amounts</h4>
        <p><strong>Subtotal:</strong> ${invoice.Currency} ${invoice.Subtotal || 0}</p>
        <p><strong>Tax:</strong> ${invoice.Currency} ${invoice.TaxAmount || 0}</p>
        <p><strong>Total:</strong> ${invoice.Currency} ${invoice.GrandTotal || 0}</p>
      </div>
      
      <div class="items">
        <h4>Line Items</h4>
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Description</th>
              <th>Qty</th>
              <th>Price</th>
              <th>Total</th>
            </tr>
          </thead>
          <tbody>
            ${invoice.InvoiceItems.map(item => `
              <tr>
                <td>${item.LineNumber}</td>
                <td>${item.Description}</td>
                <td>${item.Quantity || '-'}</td>
                <td>${item.UnitPrice || '-'}</td>
                <td>${item.LineTotal || '-'}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}
```

---

## ⚠️ Error Handling

```javascript
async function safeExtract(file) {
  try {
    const response = await fetch('http://127.0.0.1:1234/extract', {
      method: 'POST',
      body: (() => {
        const fd = new FormData();
        fd.append('file', file);
        return fd;
      })()
    });
    
    const data = await response.json();
    
    // Check for errors
    if (!response.ok || data.status === 'failed') {
      throw new Error(data.error || 'Processing failed');
    }
    
    return { success: true, data };
    
  } catch (error) {
    return { 
      success: false, 
      error: error.message || 'Network error' 
    };
  }
}

// Usage with user feedback
const result = await safeExtract(file);
if (result.success) {
  showSuccess(result.data);
} else {
  showError(result.error);
}
```

---

## 🎨 Complete Example with UI Feedback

```javascript
class InvoiceExtractor {
  constructor(apiUrl = 'http://127.0.0.1:1234') {
    this.apiUrl = apiUrl;
  }
  
  async extract(file, options = {}) {
    const {
      onProgress,
      onSuccess,
      onError,
      onStart
    } = options;
    
    // Validate
    const error = this.validate(file);
    if (error) {
      onError?.(error);
      return { success: false, error };
    }
    
    // Start
    onStart?.();
    
    // Upload
    const formData = new FormData();
    formData.append('file', file);
    
    try {
      const response = await fetch(`${this.apiUrl}/extract`, {
        method: 'POST',
        body: formData
      });
      
      const data = await response.json();
      
      if (response.ok && data.status === 'success') {
        onSuccess?.(data);
        return { success: true, data };
      } else {
        const errorMsg = data.error || 'Processing failed';
        onError?.(errorMsg);
        return { success: false, error: errorMsg };
      }
    } catch (err) {
      const errorMsg = 'Network error occurred';
      onError?.(errorMsg);
      return { success: false, error: errorMsg };
    }
  }
  
  validate(file) {
    if (!file) return 'No file selected';
    
    const allowed = ['.pdf', '.png', '.jpg', '.jpeg', '.webp'];
    const ext = '.' + file.name.split('.').pop().toLowerCase();
    
    if (!allowed.includes(ext)) {
      return `Invalid file type. Allowed: ${allowed.join(', ')}`;
    }
    
    if (file.size > 10 * 1024 * 1024) {
      return 'File too large (max 10MB)';
    }
    
    return null;
  }
  
  async checkHealth() {
    try {
      const response = await fetch(`${this.apiUrl}/health`);
      const health = await response.json();
      return health.status === 'healthy';
    } catch {
      return false;
    }
  }
}

// Usage
const extractor = new InvoiceExtractor();

document.getElementById('uploadBtn').addEventListener('click', async () => {
  const file = document.getElementById('fileInput').files[0];
  
  const result = await extractor.extract(file, {
    onStart: () => {
      console.log('Starting...');
      showSpinner();
    },
    onSuccess: (data) => {
      console.log('Success!', data);
      hideSpinner();
      displayResults(data);
    },
    onError: (error) => {
      console.error('Error:', error);
      hideSpinner();
      showErrorMessage(error);
    }
  });
});
```

---

## 📱 Axios Version

```javascript
import axios from 'axios';

const api = axios.create({
  baseURL: 'http://127.0.0.1:1234',
  timeout: 60000, // 60 seconds
});

async function extractInvoice(file) {
  const formData = new FormData();
  formData.append('file', file);
  
  try {
    const response = await api.post('/extract', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: (progressEvent) => {
        const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total);
        console.log(`Upload progress: ${percent}%`);
      }
    });
    
    return { success: true, data: response.data };
  } catch (error) {
    return { 
      success: false, 
      error: error.response?.data?.error || error.message 
    };
  }
}
```

---

## 📋 List Invoices (Dashboard)

```javascript
async function fetchInvoices(page = 1, filters = {}) {
  const params = new URLSearchParams({
    page: page,
    limit: 10,
    ...filters
  });
  
  const response = await fetch(`${API_URL}/invoices?${params}`);
  return await response.json();
}

// Usage
fetchInvoices(1, { search: 'Tech Corp' }).then(result => {
  console.log('Invoices:', result.data);
  console.log('Total:', result.pagination.total_records);
});
```

---

## 📈 Get Dashboard Stats

```javascript
async function getStats() {
  const response = await fetch(`${API_URL}/dashboard/stats`);
  return await response.json();
}

// Usage
getStats().then(stats => {
  document.getElementById('total-invoices').textContent = stats.total_processed;
  document.getElementById('total-value').textContent = `$${stats.total_value_extracted}`;
});
```

---

## 🔄 API Endpoints Summary

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/` | GET | API info |
| `/health` | GET | Health check |
| `/invoices` | GET | List invoices (Paginated) |
| `/invoices/{id}` | GET | Invoice details |
| `/dashboard/stats` | GET | Dashboard statistics |
| `/extract` | POST | Upload invoice |
| `/extract-folder` | POST | Server batch process |


---

## 🎯 Common Status Codes

| Code | Meaning | Action |
|------|---------|--------|
| 200 | Success | Display results |
| 400 | Bad Request | Show error to user |
| 413 | File Too Large | Ask user to compress |
| 422 | Processing Failed | Show specific error |
| 500 | Server Error | Retry or contact support |

---

## 💡 Tips

1. **Always validate client-side first** (saves API calls)
2. **Check health before upload** (better UX)
3. **Show progress indicators** (files can take 2-5 seconds)
4. **Handle all error cases** (see FRONTEND_INTEGRATION_GUIDE.md)
5. **Use Request ID** (from headers) for debugging

---

**Need more details? See FRONTEND_INTEGRATION_GUIDE.md**
