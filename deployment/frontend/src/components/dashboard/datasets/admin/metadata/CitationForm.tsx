import { DocumentTextIcon } from '@heroicons/react/24/outline';
import { Disclosure } from '@headlessui/react';
import { InputGroup } from '@/components/_shared/InputGroup';
import { MetadataAccordion } from './MetadataAccordion';
import { type UseFormReturn } from 'react-hook-form';
import { type DatasetFormType } from '@/schema/dataset.schema';
import { TextArea } from '@/components/_shared/SimpleTextArea';

export function CitationForm({ formObj }: { formObj: UseFormReturn<DatasetFormType> }) {
    const { register } = formObj;

    return (
        <MetadataAccordion
            label={
                <>
                    <DocumentTextIcon className="h-7 w-7" />
                    Citation
                </>
            }
        >
            <Disclosure.Panel className="py-5">
                <InputGroup
                    label="Citation"
                    className="items-start"
                    info="This should be a citation for the dataset and not its associated publication."
                >
                    <TextArea
                        aria-label="Citation"
                        placeholder=""
                        type="text"
                        {...register('citation')}
                        className="h-44"
                    />
                </InputGroup>
            </Disclosure.Panel>
        </MetadataAccordion>
    );
}
