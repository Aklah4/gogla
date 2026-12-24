# GOGLA Website

Flask, Jinja2, and MongoDB application for the Girls of Gold Life Academy public
website and staff CMS.

MongoDB documents are represented by dataclasses in `app/models.py`. Each model
declares its collection and converts to a BSON-ready dictionary with
`to_document()`; `db.py` remains responsible for indexes and initial setup.

## Local setup

1. Create and activate a virtual environment.
2. Install the project: `python -m pip install -e ".[dev]"`.
3. Copy `.env.example` to `.env` and set `SECRET_KEY` and MongoDB details.
4. Start MongoDB, then initialize the database: `python -m scripts.init_indexes`.
5. Create the first staff account: `python -m scripts.seed_admin`.
6. Start the app: `python run.py`.

## Tests

Run the test suite with:

```sh
python -m pytest
```

During admin setup, enter either a username or an email address as the login
identifier. Use that same identifier to sign in; the separate name is a
display name. Existing email-based accounts continue to work. Running the
setup again with an existing identifier does not change its password.
Admins can change their own password under Site settings. The current password
is required, and the new password must be at least 12 characters. Admins can
also permanently delete individual inquiries or all inquiries from the
Inquiries page.
Admins can edit the Our Story, Our Reach, and Our Approach text for the home
and About pages separately under Site settings.

The local server listens on Flask's default development address. Do not use
Flask's development server in production. A WSGI server can load the same
application with `gunicorn run:app`.

## Payments and uploads

Set `PAYSTACK_SECRET_KEY` and `PAYSTACK_WEBHOOK_SECRET` to enable Paystack
checkout and webhook processing. Configure the provider's webhook URL as
`https://<your-domain>/webhooks/paystack`. Payment status is updated only after
signature and provider transaction verification.

### Media storage setup

1. Create a bucket and credentials with permission to put and delete objects.
2. In `.env` or the deployment environment, set `STORAGE_BUCKET` to the bucket
   name and `STORAGE_PUBLIC_BASE_URL` to its publicly readable HTTPS base URL.
   The URL may include a path prefix and must serve objects at
   `<base-url>/<object-key>`.
3. Set `STORAGE_REGION` to the bucket region. For Cloudflare R2 use `auto`.
4. Set `STORAGE_ACCESS_KEY_ID` and `STORAGE_SECRET_ACCESS_KEY` to the provider's
   credentials. For AWS, these can instead be omitted when the standard boto3
   credential chain supplies credentials, such as an instance role.
5. For AWS S3, leave `STORAGE_ENDPOINT_URL` empty. For a compatible provider,
   set it to the provider's S3 API endpoint, for example
   `https://<account-id>.r2.cloudflarestorage.com` for R2. This API endpoint
   is separate from the public URL. Use a public bucket URL or custom domain
   configured with the provider for `STORAGE_PUBLIC_BASE_URL`.
6. Restart the application after changing configuration. Keep production
   credentials in the deployment platform's secret manager.

AWS uploads request AES256 server-side encryption explicitly. Custom endpoints
do not receive that AWS-specific header; configure encryption according to the
provider (R2 encrypts objects by default). MongoDB stores file metadata, not
file contents. Featured images and the media library use the same bucket.
The image Content Security Policy permits same-origin images and the configured
public storage origin; image URLs on other hosts will be blocked.

Admins and editors can upload the home page's About Us image from the Media
page. Use a JPG, PNG, or WebP file no larger than 3 MB and provide alt text.
Replacing it changes the displayed image without deleting the previous file.
About uploads appear as drafts in the media library so they do not automatically
change other published image displays.

## Railway deployment

Connect the GitHub repository to Railway and deploy from the project root.
`requirements.txt` installs the project dependencies and Gunicorn. The
`Procfile` starts the web service with Gunicorn and binds it to Railway's
assigned port.

Set these variables in the Railway service before deploying:

- `APP_ENV=production`
- `SECRET_KEY` to a long, randomly generated value
- `MONGODB_URI` and, if needed, `MONGODB_DATABASE`
- `PAYSTACK_SECRET_KEY` and `PAYSTACK_WEBHOOK_SECRET` for payment processing

The app requires the production secret key, MongoDB URI, and Paystack secret
key at startup. Make sure the MongoDB deployment accepts connections from
Railway. Create the first staff account by running `python -m scripts.seed_admin`
in the Railway service shell after the first successful deployment. Database
indexes and initial site settings are initialized by the app at startup.

Add the optional storage and mail variables described below when configuring
uploads and email. Keep all credentials in Railway variables, never in source
control or `.env.example`.

## Other deployment notes

- Set MongoDB TLS/authentication settings, storage credentials, and mail
  configuration in the hosting environment as needed.
- Use a MongoDB replica set for production, schedule backups, and configure
  `RATELIMIT_STORAGE_URI` to a shared Redis service when running multiple
  application workers.
- Serve the app behind HTTPS; production configuration enables secure session
  cookies.
- Keep admin access restricted to trusted staff and grant finance permissions
  only to staff who need donor/payment records.
