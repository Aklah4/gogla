from app.media.embeds import trusted_embed_url


def test_youtube_links_become_privacy_enhanced_embeds():
    assert trusted_embed_url("https://youtu.be/AbCdEfGhI_1") == (
        "https://www.youtube-nocookie.com/embed/AbCdEfGhI_1"
    )


def test_untrusted_or_invalid_links_are_not_iframe_embeds():
    assert trusted_embed_url("https://example.org/video/123") is None
    assert trusted_embed_url("javascript:alert(1)") is None


def test_facebook_embed_uses_fixed_provider_host():
    result = trusted_embed_url("https://www.facebook.com/gogla/videos/123/")

    assert result.startswith("https://www.facebook.com/plugins/video.php?href=")
