import React from 'react';
import Header from '@/components/_shared/Header';
import Layout from '@/components/dashboard/Layout';
import DatasetList from '@/components/dashboard/datasets/DatasetList';
import Footer from '@/components/_shared/Footer';
import { NextSeo } from 'next-seo';
import { env } from '@/env.mjs';
import {
    type GetServerSidePropsContext,
    type InferGetServerSidePropsType,
} from 'next';
import superjson from 'superjson';
import { createServerSideHelpers } from '@trpc/react-query/server';
import { appRouter } from '@/server/api/root';
import { getServerAuthSession } from '../../../server/auth';
import { toPublicSession } from '@/utils/sessionPublic';

export async function getServerSideProps(context: GetServerSidePropsContext) {
    const session = await getServerAuthSession(context);
    const helpers = createServerSideHelpers({
        router: appRouter,
        ctx: { session, ip: undefined },
        transformer: superjson,
    });

    await helpers.dataset.getAllDataset.prefetch({
        search: '',
        page: { start: 0, rows: 10 },
        _isUserSearch: true,
        fq: {
            is_approved: 'true',
            draft: 'false',
        },
    });

    if (!session) {
        return {
            redirect: {
                destination: '/auth/signin',
                permanent: false,
            },
        };
    }

    return {
        props: {
            trpcState: helpers.dehydrate(),
            session: toPublicSession(session),
        },
    };
}

export default function DatasetListPage(
    props: InferGetServerSidePropsType<typeof getServerSideProps>
) {
    return (
        <>
            <NextSeo
                title={`Datasets - Dashboard`}
                description={`Datasets - Dashboard -- WRI Open Data Catalog, WRI Data Explorer`}
                openGraph={{
                    title: `Datasets - Dashboard`,
                    description: `Datasets - Dashboard -- WRI Open Data Catalog, WRI Data Explorer`,
                    url: `${env.NEXT_PUBLIC_NEXTAUTH_URL}/dashboard/datasets`,
                }}
            />
            <Header />
            <Layout>
                <DatasetList />
            </Layout>
            <Footer style="mt-0" />
        </>
    );
}
