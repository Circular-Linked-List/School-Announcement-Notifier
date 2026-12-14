# Architecture

This document describes the high-level architecture of school-announcement-notifier

## Overview

## Code Map

## `apps/news-updater`

This is an app to get latest news, perform the text-classification, and put the results into the datebase.

Written in Rust.

## `tools/get-news`

This is a manually triggered tool to gets a target number of news.
Mostly use to get all the news.

Written in JavaScript.

## `apps/api-service`

The api service. Deploying on Cloudflare Workers

Written in TypeScript

## `apps/web`

It is the frontend, which is built with Next.js. Running on Cloudflare Workers.

Written in TypeScript.

## `apps/dc-bot`

It is the dc-bot

Written in Golang.

## Cross-Cutting Concerns
