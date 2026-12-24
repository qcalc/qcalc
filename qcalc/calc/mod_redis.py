# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Publish calculator actions and connectivity checks through Redis.

import json
from django.conf import settings
import redis
import logging

logger = logging.getLogger(__name__)

pubsub_client = None

if settings.DEFAULT_CACHE_ALIAS == "redis":
    pubsub_client = redis.Redis(host=settings.REDIS_HOST, port=settings.REDIS_PORT,
                                db=settings.REDIS_DB)


def redis_pubsub_active():
    return settings.REDIS_PUBSUB == "1" and settings.DEFAULT_CACHE_ALIAS == "redis"


def redis_publish_action(channel, **kwargs):
    # Function to publish notifications to Redis
    if not redis_pubsub_active(): return
    pubsub_client.publish(channel, json.dumps(kwargs))


def redis_publish_check():
    if not redis_pubsub_active(): return
    try:
        # Define action and kwargs
        action = 'qcalc_channel'
        kwargs = {'key': 'value'}

        # Publish message
        if pubsub_client.ping():  # Check connection
            message = json.dumps(kwargs)  # Serialize kwargs
            if action:  # Validate channel name
                pubsub_client.publish(action, message)
                logger.info("Message published successfully to Redis channel.")
            else:
                logger.error(f">>> PRC: Invalid channel name {action}.")
        else:
            logger.error(">>> PRC: Redis server is not reachable.")
    except Exception as e:
        logger.error(f">>> PRC: {e}")


if __name__ == '__main__':
    redis_publish_check()
