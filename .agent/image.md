# Image Generation Models (AtlasCloud)

This document is the backend reference for AtlasCloud image generation and image-edit model contracts used by PaperLab Image Studio Tier A flows.

## Integration Context (PaperLab Backend)

- Atlas base endpoint root: `https://api.atlascloud.ai/api/v1`
- Start generation endpoint: `POST /model/generateImage`
- Poll result endpoint: `GET /model/result/{request_id}`
- Poll prediction endpoint (used by backend for adaptive status checks): `GET /model/prediction/{request_id}`
- Runtime env mapping:
  - `ATLAS_BASE_URL`
  - `ATLAS_IMAGE_MODEL`
  - `ATLAS_IMAGE_EDIT_MODEL`
  - `ATLAS_IMAGE_SIZE`
  - `ATLAS_MAX_IMAGES`
  - `ATLAS_OUTPUT_FORMAT`
  - `ATLAS_PROMPT_OPTIMIZE_MODE`
- Backend request bound: frontend/user `num_images` is clamped to `1..6` in API + worker path for cost/reliability control.

---

# bytedance/seedream-v5.0-lite/sequential

> ByteDance next-generation image model with batch generation support. Generate up to 15 related images in a single request.

## Overview

- **Endpoint**: `https://api.atlascloud.ai/api/v1/model/generateImage`
- **Model ID**: `bytedance/seedream-v5.0-lite/sequential`

## API Information

This model can be used via HTTP API or client libraries.
See the input and output schema below, as well as usage examples.

### Input Schema

The API accepts the following input parameters:

- **`model`** (`string`, _required_):
  model name
  - Default: `"bytedance/seedream-v5.0-lite/sequential"`

- **`prompt`** (`string`, _required_):
  The positive prompt for the generation. Recommended length: under 600 English words.

- **`size`** (`string`, _optional_):
  Output image size in `WIDTH*HEIGHT` pixels. 16 preset resolutions at 2K and 3K tiers. Total pixel range: `[3,686,400, 10,404,496]`. Aspect ratio range: `[1/16, 16]`.
  - Default: `"2048*2048"`
  - Options: `"2048*2048"`, `"2304*1728"`, `"1728*2304"`, `"2848*1600"`, `"1600*2848"`, `"2496*1664"`, `"1664*2496"`, `"3136*1344"`, `"3072*3072"`, `"3456*2592"`, `"2592*3456"`, `"4096*2304"`, `"2304*4096"`, `"2496*3744"`, `"3744*2496"`, `"4704*2016"`

- **`max_images`** (`integer`, _optional_):
  The maximum number of images to generate (1-15). The total of input reference images plus generated images must not exceed 15.
  - Default: `1`

- **`output_format`** (`string`, _optional_):
  Output image file format. Seedream v5.0 Lite supports both JPEG and PNG output.
  - Default: `"jpeg"`
  - Options: `"jpeg"`, `"png"`

- **`optimize_prompt_options`** (`object`, _optional_):
  Prompt optimization configuration. Standard mode produces higher quality with longer generation time. Fast mode is quicker with average quality.

- **`enable_base64_output`** (`boolean`, _optional_):
  If enabled, the output will be encoded into a BASE64 string instead of a URL. This property is only available through the API.
  - Default: `false`

**Required Parameters Example**:

```json
{
  "model": "bytedance/seedream-v5.0-lite/sequential",
  "prompt": ""
}
```

**Full Example**:

```json
{
  "model": "bytedance/seedream-v5.0-lite/sequential",
  "prompt": "",
  "size": "2048*2048",
  "max_images": 1,
  "output_format": "jpeg",
  "optimize_prompt_options": "",
  "enable_base64_output": false
}
```

### Output Schema

The API returns the following output format:

- **`created_at`** (`string (date-time)`, _optional_):
  ISO timestamp of when the request was created (e.g., `"2023-04-01T12:34:56.789Z"`).

- **`has_nsfw_contents`** (`array`, _optional_):
  Array of boolean values indicating NSFW detection for each output.

- **`id`** (`string`, _optional_):
  Unique identifier for the prediction, the ID of the prediction to get.

- **`model`** (`string`, _optional_):
  Model ID used for the prediction.

- **`outputs`** (`array`, _optional_):
  Array of URLs to the generated content (empty when status is not completed).

- **`status`** (`string`, _optional_):
  Status of the task: created, processing, completed, or failed.

- **`urls`** (`object`, _optional_):
  Object containing related API endpoints.

**Example Response**:

```json
{
  "created_at": "",
  "has_nsfw_contents": [],
  "id": "",
  "model": "",
  "outputs": [],
  "status": "",
  "urls": {}
}
```

## Usage Examples

### cURL

```bash
# Step 1: Start generation
curl -X POST "https://api.atlascloud.ai/api/v1/model/generateImage" \
  -H "Authorization: Bearer $ATLASCLOUD_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
  "model": "bytedance/seedream-v5.0-lite/sequential",
  "size": "2048*2048",
  "max_images": 1,
  "output_format": "jpeg",
  "enable_base64_output": false
}'

# Response will contain: {"code": 200, "data": {"id": "prediction_id"}}

# Step 2: Poll for result (replace {prediction_id} with actual ID)
curl -X GET "https://api.atlascloud.ai/api/v1/model/result/{request_id}" \
  -H "Authorization: Bearer $ATLASCLOUD_API_KEY"

# Keep polling until status is "completed", "succeeded" or "failed"
# When completed, outputs will contain the generated content URL(s)
```

## Additional Resources

### Documentation

- [Model Playground](https://www.atlascloud.ai/models/bytedance/seedream-v5.0-lite/sequential)

---

# bytedance/seedream-v5.0-lite/edit-sequential

> ByteDance next-generation image editing model with batch generation support. Edit multiple images while preserving facial features and details.

## Overview

- **Endpoint**: `https://api.atlascloud.ai/api/v1/model/generateImage`
- **Model ID**: `bytedance/seedream-v5.0-lite/edit-sequential`

## API Information

This model can be used via HTTP API or client libraries.
See the input and output schema below, as well as usage examples.

### Input Schema

The API accepts the following input parameters:

- **`model`** (`string`, _required_):
  model name
  - Default: `"bytedance/seedream-v5.0-lite/edit-sequential"`

- **`prompt`** (`string`, _required_):
  The positive prompt for the generation. Recommended length: under 600 English words.

- **`images`** (`array`, _optional_):
  The images to edit. Accepts URLs or Base64 data URLs. A maximum of 14 reference images can be uploaded. Supported formats: JPEG, PNG, WEBP, BMP, TIFF, GIF.

- **`size`** (`string`, _optional_):
  Output image size in `WIDTH*HEIGHT` pixels. 16 preset resolutions at 2K and 3K tiers. Total pixel range: `[3,686,400, 10,404,496]`. Aspect ratio range: `[1/16, 16]`.
  - Default: `"2048*2048"`
  - Options: `"2048*2048"`, `"2304*1728"`, `"1728*2304"`, `"2848*1600"`, `"1600*2848"`, `"2496*1664"`, `"1664*2496"`, `"3136*1344"`, `"3072*3072"`, `"3456*2592"`, `"2592*3456"`, `"4096*2304"`, `"2304*4096"`, `"2496*3744"`, `"3744*2496"`, `"4704*2016"`

- **`max_images`** (`integer`, _optional_):
  The maximum number of images to generate (1-15). The total of input reference images plus generated images must not exceed 15.
  - Default: `1`

- **`output_format`** (`string`, _optional_):
  Output image file format. Seedream v5.0 Lite supports both JPEG and PNG output.
  - Default: `"jpeg"`
  - Options: `"jpeg"`, `"png"`

- **`optimize_prompt_options`** (`object`, _optional_):
  Prompt optimization configuration. Standard mode produces higher quality with longer generation time. Fast mode is quicker with average quality.

- **`enable_base64_output`** (`boolean`, _optional_):
  If enabled, the output will be encoded into a BASE64 string instead of a URL. This property is only available through the API.
  - Default: `false`

**Required Parameters Example**:

```json
{
  "model": "bytedance/seedream-v5.0-lite/edit-sequential",
  "prompt": ""
}
```

**Full Example**:

```json
{
  "model": "bytedance/seedream-v5.0-lite/edit-sequential",
  "prompt": "",
  "images": "",
  "size": "2048*2048",
  "max_images": 1,
  "output_format": "jpeg",
  "optimize_prompt_options": "",
  "enable_base64_output": false
}
```

### Output Schema

The API returns the following output format:

- **`created_at`** (`string (date-time)`, _optional_):
  ISO timestamp of when the request was created (e.g., `"2023-04-01T12:34:56.789Z"`).

- **`has_nsfw_contents`** (`array`, _optional_):
  Array of boolean values indicating NSFW detection for each output.

- **`id`** (`string`, _optional_):
  Unique identifier for the prediction, the ID of the prediction to get.

- **`model`** (`string`, _optional_):
  Model ID used for the prediction.

- **`outputs`** (`array`, _optional_):
  Array of URLs to the generated content (empty when status is not completed).

- **`status`** (`string`, _optional_):
  Status of the task: created, processing, completed, or failed.

- **`urls`** (`object`, _optional_):
  Object containing related API endpoints.

**Example Response**:

```json
{
  "created_at": "",
  "has_nsfw_contents": [],
  "id": "",
  "model": "",
  "outputs": [],
  "status": "",
  "urls": {}
}
```

## Usage Examples

### cURL

```bash
# Step 1: Start generation
curl -X POST "https://api.atlascloud.ai/api/v1/model/generateImage" \
  -H "Authorization: Bearer $ATLASCLOUD_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
  "model": "bytedance/seedream-v5.0-lite/edit-sequential",
  "size": "2048*2048",
  "max_images": 1,
  "output_format": "jpeg",
  "enable_base64_output": false
}'

# Response will contain: {"code": 200, "data": {"id": "prediction_id"}}

# Step 2: Poll for result (replace {prediction_id} with actual ID)
curl -X GET "https://api.atlascloud.ai/api/v1/model/result/{request_id}" \
  -H "Authorization: Bearer $ATLASCLOUD_API_KEY"

# Keep polling until status is "completed", "succeeded" or "failed"
# When completed, outputs will contain the generated content URL(s)
```

## Additional Resources

### Documentation

- [Model Playground](https://www.atlascloud.ai/models/bytedance/seedream-v5.0-lite/edit-sequential)
