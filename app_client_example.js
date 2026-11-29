// Connect your Node.js / Express app to Dr. Aishu 24/7 API
const express = require('express');
const axios = require('axios');
const FormData = require('form-data');
const multer = require('multer');

const app = express();
app.use(express.json());
const upload = multer();

const DR_AISHU_URL = process.env.DR_AISHU_URL || 'http://localhost:8080';

// 1. Send query (+ optional image) from your app and get AI output
app.post('/api/ask-ai', upload.single('image'), async (req, res) => {
  try {
    const form = new FormData();
    form.append('symptoms', req.body.symptoms);
    form.append('age_group', req.body.ageGroup || 'Adults 18+');
    form.append('duration', req.body.duration || 'Unknown');
    if (req.body.userId) form.append('app_user_id', req.body.userId);
    if (req.file) {
      form.append('image', req.file.buffer, { filename: req.file.originalname });
    }

    const { data } = await axios.post(`${DR_AISHU_URL}/consult`, form, {
      headers: form.getHeaders(),
    });
    res.json(data); // Contains consultation_id + report + matched_medicines
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

// 2. Send user/doctor rating so the query is flagged for retraining
app.post('/api/rate-ai', async (req, res) => {
  try {
    const { consultationId, rating, correctedGuidance, reviewerRole } = req.body;
    const { data } = await axios.post(`${DR_AISHU_URL}/feedback`, {
      consultation_id: consultationId,
      rating,
      corrected_guidance: correctedGuidance || null,
      reviewer_role: reviewerRole || 'User',
    });
    res.json(data);
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

app.listen(3000, () => console.log('App server running on port 3000'));
